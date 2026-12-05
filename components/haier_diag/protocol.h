#pragma once
// Pure C++17 core, shared by firmware and host tests. No ESPHome/IDF dependency.
#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>

namespace haier {
inline uint32_t timeout_symbols(uint32_t baud,uint8_t bits,uint8_t parity,uint8_t stop,uint32_t gap_us) {
  uint64_t symbol_numerator=uint64_t(1+bits+(parity?1:0)+stop)*1000000;
  return std::max<uint32_t>(1,std::min<uint32_t>(64,uint32_t((uint64_t(gap_us)*baud+symbol_numerator-1)/symbol_numerator)));
}
inline uint32_t idle_estimate_us(uint32_t baud,uint8_t bits,uint8_t parity,uint8_t stop,uint32_t gap_us,uint8_t bit_quantum=8) {
  // ESP32 APB timeout rounds to 8 bits; ESP32-S3 counts individual bit periods.
  uint32_t nbits=timeout_symbols(baud,bits,parity,stop,gap_us)*(1+bits+(parity?1:0)+stop);
  nbits=((nbits+bit_quantum-1)/bit_quantum)*bit_quantum;
  return uint32_t((uint64_t(nbits)*1000000+baud-1)/baud);
}
inline uint8_t xor8(const uint8_t *p, size_t n) {
  uint8_t c = 0; while (n--) c ^= *p++; return c;
}
inline uint8_t sum8(const uint8_t *p, size_t n) {
  uint8_t c = 0; while (n--) c += *p++; return c;
}
inline uint8_t crc8(const uint8_t *p, size_t n, uint8_t poly = 0x07, uint8_t c = 0) {
  while (n--) { c ^= *p++; for (int i=0;i<8;i++) c = c & 0x80 ? (c<<1)^poly : c<<1; } return c;
}
inline uint16_t modbus(const uint8_t *p, size_t n) {
  uint16_t c = 0xffff;
  while (n--) { c ^= *p++; for (int i=0;i<8;i++) c = c & 1 ? (c>>1)^0xa001 : c>>1; } return c;
}
inline uint16_t ccitt(const uint8_t *p, size_t n, uint16_t c = 0xffff) {
  while (n--) { c ^= uint16_t(*p++)<<8; for (int i=0;i<8;i++) c = c & 0x8000 ? (c<<1)^0x1021 : c<<1; } return c;
}
inline bool reference_shape(const std::vector<uint8_t> &f) {
  return f.size() >= 6 && f.size() <= 255 && f[0] == 0xa5 && f[2] == f.size() && f.back() == 0x5a;
}
inline bool reference_crc(const std::vector<uint8_t> &f) {
  return f.size()>=8 && reference_shape(f) && modbus(f.data()+1, f.size()-4) == (f[f.size()-3] | uint16_t(f[f.size()-2])<<8);
}
inline std::string display(const std::vector<uint8_t> &f, int mode) {
  std::string s; char b[8];
  for (auto v : f) {
    if (mode == 2) s += v >= 32 && v < 127 ? char(v) : '.';
    else { if (!s.empty()) s += ' '; std::snprintf(b,sizeof(b),mode==0?"%02X":"%u",v); s += b; }
  }
  return s;
}

// Timeout-based generic segmentation; never assumes headers or checksums.
class GapFramer {
 public:
  uint64_t start{0}, end{0};
  std::vector<uint8_t> data;
  bool truncated{false};
  void reset() { data.clear(); start=end=0; truncated=false; }
  template<class Emit> void flush(Emit emit, const char *why) {
    if (!data.empty()) emit(data,start,end,why);
    reset();
  }
  template<class Emit> void feed(const uint8_t *p, size_t n, uint64_t first, uint64_t last,
                                 bool timeout, uint32_t gap, Emit emit) {
    if (!data.empty() && first > end && first-end >= gap) flush(emit,"gap");
    if (data.empty()) start=first;
    for (size_t i=0;i<n;i++) {
      if (data.size()==256) { flush(emit,"limit"); start=first; }
      data.push_back(p[i]);
      end=last;
    }
    if (timeout) flush(emit,"timeout");
  }
};

// Independent optional hypothesis. Bad lengths, CRCs and unknown addresses do not
// discard raw data. Search within incomplete candidates to recover from noise.
class ReferenceFramer {
 public:
  std::vector<uint8_t> data;
  void reset() { data.clear(); }
  template<class Emit> void feed(const uint8_t *p, size_t n, Emit emit) {
    for (size_t k=0;k<n;k++) {
      data.push_back(p[k]);
      bool found=true;
      while (found) {
        found=false;
        for (size_t i=0;i+3<=data.size();i++) {
          if (data[i]!=0xa5 || data[i+2]<6) continue;
          size_t len=data[i+2];
          if (i+len>data.size() || data[i+len-1]!=0x5a) continue;
          emit(std::vector<uint8_t>(data.begin()+i,data.begin()+i+len));
          data.erase(data.begin(),data.begin()+i+len); found=true; break;
        }
      }
      if (data.size()>512) data.erase(data.begin(),data.begin()+256);
    }
  }
};

struct ScanResult {
  uint32_t bytes{0}, errors{0}, unique{0}, repeated{0}, headers{0}, frames{0};
  float score{-100};
};
// Small, protocol-independent scan evidence: count diversity and recurrence of
// idle-delimited bursts, independent of how the IDF split a burst into chunks.
class ScanEvidence {
 public:
  void reset() { histogram_.fill(0); signatures_.fill(0); result_={}; hash_=2166136261u; length_=0; slot_=0; }
  void feed(const uint8_t *p,size_t n,bool timeout) {
    result_.bytes+=uint32_t(n);
    for(size_t i=0;i<n;i++) {
      histogram_[p[i]]++; result_.headers+=(p[i]==0xa5);
      hash_=(hash_^p[i])*16777619u; length_++;
    }
    if(timeout && length_) {
      result_.frames++;
      uint32_t signature=hash_^length_; if(!signature) signature=1;
      if(std::find(signatures_.begin(),signatures_.end(),signature)!=signatures_.end()) result_.repeated++;
      else { signatures_[slot_]=signature; slot_=(slot_+1)%signatures_.size(); }
      hash_=2166136261u; length_=0;
    }
  }
  ScanResult finish(uint32_t errors) const {
    auto r=result_; r.errors=errors;
    r.unique=uint32_t(std::count_if(histogram_.begin(),histogram_.end(),[](uint32_t n){return n!=0;}));
    auto largest=*std::max_element(histogram_.begin(),histogram_.end());
    if(r.bytes<16 || r.unique<3 || double(largest)/r.bytes>.98) { r.score=-100; return r; }
    float recurrence=r.frames>1?float(r.repeated)/(r.frames-1):0;
    float error_penalty=std::min(100.f,1000.f*errors/r.bytes);
    r.score=10.f+20.f*recurrence+std::min<uint32_t>(r.frames,10)*.5f+
      std::min<uint32_t>(r.bytes,128)/128.f-error_penalty;
    return r;
  }
 private:
  std::array<uint32_t,256> histogram_{};
  std::array<uint32_t,16> signatures_{};
  ScanResult result_;
  uint32_t hash_{2166136261u}, length_{0};
  size_t slot_{0};
};

struct Group {
  uint32_t key{0}, count{0}, repeats{0};
  std::vector<uint8_t> last, variable;
};
class Summary {
 public:
  std::array<Group,16> groups{};
  uint64_t frames{0}, reference_ok{0}, checksum_hits{0}, repeats{0};
  std::vector<uint8_t> latest;
  std::string hypotheses, variable;
  void observe(const std::vector<uint8_t> &f) {
    if (f.empty()) return;
    frames++; latest=f;
    uint32_t key=uint32_t(f.size())<<24 | uint32_t(f[0])<<16;
    if (reference_shape(f)) key = uint32_t(f.size())<<24 | uint32_t(f[1])<<16 | uint32_t(f[3])<<8 | f[4];
    Group *g=nullptr;
    for(auto &x:groups) if(x.count && x.key==key) { g=&x; break; }
    if(!g) { g=&*std::min_element(groups.begin(),groups.end(),[](const Group&a,const Group&b){return a.count<b.count;});
      *g=Group{}; g->key=key; g->variable.resize(f.size(),0); }
    if(g->last==f) { g->repeats++; repeats++; }
    if(g->last.size()==f.size()) for(size_t i=0;i<f.size();i++) g->variable[i] |= g->last[i]^f[i];
    g->last=f; g->count++; variable.clear();
    for(size_t i=0;i<g->variable.size();i++) if(g->variable[i]) variable+=std::to_string(i)+":"+std::to_string(g->variable[i])+" ";
    hypotheses.clear();
    for(size_t skip=0;skip<=1 && skip+1<f.size();skip++) {
      // Check last byte, or byte before a possible trailer. PC explores more ranges.
      for(size_t trailer=0;trailer<=1;trailer++) {
        if(f.size()<=skip+trailer+1) continue;
        size_t pos=f.size()-trailer-1, n=pos-skip;
        std::string suffix="@"+std::to_string(skip)+":"+std::to_string(pos)+" ";
        if(xor8(f.data()+skip,n)==f[pos]) hypotheses+="XOR"+suffix;
        if(sum8(f.data()+skip,n)==f[pos]) hypotheses+="SUM8"+suffix;
        if(crc8(f.data()+skip,n)==f[pos]) hypotheses+="CRC8"+suffix;
        if(pos<=skip+1) continue;
        pos--; n=pos-skip;
        uint16_t le=f[pos]|uint16_t(f[pos+1])<<8, be=uint16_t(f[pos])<<8|f[pos+1];
        auto m=modbus(f.data()+skip,n), c=ccitt(f.data()+skip,n);
        suffix="@"+std::to_string(skip)+":"+std::to_string(pos)+" ";
        if(m==le) hypotheses+="MODBUS-LE"+suffix;
        if(m==be) hypotheses+="MODBUS-BE"+suffix;
        if(c==le) hypotheses+="CCITT-LE"+suffix;
        if(c==be) hypotheses+="CCITT-BE"+suffix;
      }
    }
    if(reference_crc(f)) reference_ok++;
    if(!hypotheses.empty()) checksum_hits++;
  }
};
}  // namespace haier
