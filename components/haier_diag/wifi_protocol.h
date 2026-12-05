#pragma once
#include "protocol.h"

namespace haier {
inline uint16_t arc(const uint8_t *p,size_t n) {
  uint16_t crc=0;
  while(n--) { crc^=*p++; for(int i=0;i<8;i++) crc=crc&1?(crc>>1)^0xa001:crc>>1; }
  return crc;
}
struct WifiFrame {
  std::vector<uint8_t> wire, logical;
  bool checksum_ok{false}, crc_present{false}, crc_ok{false};
  uint8_t type{0};
  bool valid() const { return checksum_ok && (!crc_present || crc_ok); }
  bool init_candidate() const { return type==0x61 || type==0x62 || type==0x70 || type==0x71 || type==0x7c || type==0x7d; }
};
// Observer only. FF FF transport shared by some Haier appliance families;
// neither the framing nor a valid CRC establishes a fridge command mapping.
class WifiFramer {
 public:
  std::vector<uint8_t> data;
  void reset() { data.clear(); }
  template<class Emit> void feed(const uint8_t *p,size_t n,Emit emit) {
    for(size_t k=0;k<n;k++) {
      data.push_back(p[k]);
      while(data.size()>=2) {
        if(data[0]!=0xff || data[1]!=0xff) { data.erase(data.begin()); continue; }
        std::vector<uint8_t> logical{0xff,0xff}; size_t pos=2, target=0;
        bool bad=false, incomplete=false;
        while(!target || logical.size()<target) {
          if(pos>=data.size()) { incomplete=true; break; }
          uint8_t value=data[pos++];
          if(value==0xff) {
            if(pos>=data.size()) { incomplete=true; break; }
            if(data[pos++]!=0x55) { bad=true; break; }
          }
          logical.push_back(value);
          if(logical.size()==3 && (value<8 || value>241)) { bad=true; break; }
          if(logical.size()>=4) target=logical[2]+3+((logical[3]&0x40)?2:0);
        }
        if(bad) { data.erase(data.begin()); continue; }
        if(incomplete) break;
        WifiFrame f; f.logical=logical; f.wire.assign(data.begin(),data.begin()+pos);
        f.type=logical[9]; f.crc_present=(logical[3]&0x40)!=0;
        size_t checksum_pos=size_t(logical[2])+2;
        uint8_t sum=0;
        for(size_t i=2;i<checksum_pos;i++) { sum+=logical[i]; if(logical[i]==0xff) sum+=0x55; }
        f.checksum_ok=sum==logical[checksum_pos];
        f.crc_ok=f.crc_present && arc(logical.data()+2,checksum_pos-2)==
          uint16_t(uint16_t(logical[checksum_pos+1])<<8|logical[checksum_pos+2]);
        emit(f); data.erase(data.begin(),data.begin()+pos);
      }
      if(data.size()>1024) data.erase(data.begin(),data.end()-1);
    }
  }
};
}
