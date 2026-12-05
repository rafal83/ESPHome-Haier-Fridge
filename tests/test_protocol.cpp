#include "components/haier_diag/protocol.h"
#include "components/haier_diag/wifi_protocol.h"
#include "components/haier_diag/emulation.h"
#include <cassert>
#include <iostream>
#include "test_cn3.h"
#include <iomanip>

static std::vector<uint8_t> frame() {
  std::vector<uint8_t> f(28,0);
  f[0]=0xa5; f[1]=0xfc; f[2]=28; f[3]=0xff; f[4]=3; f[6]=4; f[7]=6; f[27]=0x5a;
  auto crc=haier::modbus(f.data()+1,f.size()-4);
  f[25]=crc&255; f[26]=crc>>8;
  return f;
}
int main(int argc, char **argv) {
  if (argc == 2 && std::string(argv[1]) == "--cn3-edges") {
    haier_cn3_protocol::Decoder decoders[2];
    unsigned ch, level;
    uint64_t us;
    auto emit = [&](const haier_cn3_protocol::Frame &f) {
        std::cout << std::dec << ch << ' ' << f.start_us << ' ' << f.end_us << ' '
                  << f.structure_ok << ' ' << f.checksum_ok << ' ' << f.corrected << ' ';
        for (auto byte : f.data) std::cout << std::hex << std::setw(2) << std::setfill('0') << unsigned(byte);
        std::cout << '\n';
    };
    while (std::cin >> ch >> us >> level) {
      if (ch > 1 || level > 1) return 2;
      decoders[ch].edge(us, level, emit);
    }
    for (ch = 0; ch < 2; ++ch) decoders[ch].end_capture(emit);
    return 0;
  }
  test_cn3();
  assert(haier::timeout_symbols(9600,8,0,1,5000)==5);
  assert(haier::idle_estimate_us(9600,8,0,1,5000)==5834);
  assert(haier::idle_estimate_us(9600,8,0,1,5000,1)==5209); // S3, no /8 rounding.
  assert(haier::timeout_symbols(115200,8,1,2,1000000)==64);
  const uint8_t p[]={'1','2','3','4','5','6','7','8','9'};
  assert(haier::modbus(p,9)==0x4b37);
  assert(haier::ccitt(p,9)==0x29b1);
  assert(haier::ccitt(p,9,0)==0x31c3);
  assert(haier::crc8(p,9)==0xf4);
  assert(haier::xor8(p,9)==0x31);
  assert(haier::sum8(p,9)==0xdd);
  assert(haier::arc(p,9)==0xbb3d);
  haier::WifiFramer wifi;
  std::vector<haier::WifiFrame> wf;
  const std::vector<uint8_t> version={0xff,0xff,0x0a,0,0,0,0,0,0,0x61,0,7,0x72};
  const std::vector<uint8_t> device_id={0xff,0xff,8,0x40,0,0,0,0,0,0x70,0xb8,0x86,0x41};
  for(auto b:version) wifi.feed(&b,1,[&](const haier::WifiFrame&f){wf.push_back(f);});
  wifi.feed(device_id.data(),device_id.size(),[&](const haier::WifiFrame&f){wf.push_back(f);});
  assert(wf.size()==2 && wf[0].valid() && wf[0].init_candidate() && wf[1].crc_ok);
  auto corrupt=device_id; corrupt.back()^=1;
  wifi.feed(corrupt.data(),corrupt.size(),[&](const haier::WifiFrame&f){wf.push_back(f);});
  assert(wf.size()==3 && !wf.back().valid());
  haier::EmulationSequence em;
  assert(!em.arm(0,10000)); // No validated allowlist -> no possible frame.
  em.steps={{{},version,100},{device_id,version,20}};
  assert(em.arm(0,10000));
  assert(!em.pending(99999) && *em.pending(100000)==version);
  em.sent(100000);
  assert(!em.pending(200000));
  em.receive(corrupt.data(),corrupt.size(),true,200000);
  assert(!em.pending(300000));
  em.receive(device_id.data(),4,false,300000);
  em.receive(device_id.data()+4,device_id.size()-4,true,310000);
  assert(!em.pending(329999) && *em.pending(330000)==version);
  em.sent(330000); assert(!em.active(330000));
  assert(em.arm(1000000,1000));
  assert(!em.pending(2000000)); // Lifetime reached, no retry.
  em.steps[1].trigger.clear(); assert(!em.arm(3000000,1000));
  assert(haier::modbus(p,0)==0xffff);
  haier::ScanEvidence evidence;
  assert(evidence.finish(0).score==-100);
  const uint8_t stuck[]={0,0,0,0,0,0,0,0};
  for(int i=0;i<8;i++) evidence.feed(stuck,8,true);
  assert(evidence.finish(0).score==-100);
  evidence.reset();
  for(int i=0;i<10;i++) { evidence.feed(p,4,false); evidence.feed(p+4,5,true); }
  auto ranked=evidence.finish(0);
  assert(ranked.frames==10 && ranked.repeated==9 && ranked.unique==9);
  assert(ranked.score>evidence.finish(10).score);
  assert(ranked.score>30);
  assert(haier::reference_crc(frame()));
  auto bad=frame(); bad[6]^=1;
  assert(!haier::reference_crc(bad));
  assert(haier::reference_shape(bad));

  haier::ReferenceFramer parser;
  std::vector<std::vector<uint8_t>> received;
  auto save=[&](const std::vector<uint8_t>& f){received.push_back(f);};
  std::vector<uint8_t> stream={0xff,0xa5,0xfc,0xff,0x21}; // false incomplete long header
  auto f=frame(); stream.insert(stream.end(),f.begin(),f.end());
  stream.insert(stream.end(),bad.begin(),bad.end());
  for(auto b:stream) parser.feed(&b,1,save);
  assert(received.size()==2 && received[0]==f && received[1]==bad);
  std::vector<uint8_t> noise(10000,0x77);
  wifi.feed(noise.data(),noise.size(),[](const haier::WifiFrame&){});
  assert(wifi.data.size()<=1024);
  parser.feed(noise.data(),noise.size(),save);
  assert(parser.data.size()<=512);
  parser.reset(); assert(parser.data.empty());

  haier::GapFramer gap;
  std::vector<std::string> reasons;
  auto savegap=[&](const std::vector<uint8_t>& v,uint64_t a,uint64_t b,const char *reason){
    assert(!v.empty()); assert(a<=b); reasons.emplace_back(reason);
  };
  gap.feed(p,4,100,200,false,5000,savegap);
  gap.feed(p+4,5,201,300,true,5000,savegap);
  assert(reasons.size()==1 && reasons[0]=="timeout");
  gap.feed(p,9,10000,11000,false,5000,savegap);
  gap.feed(p,9,20000,21000,false,5000,savegap);
  assert(reasons.back()=="gap");
  gap.flush(savegap,"end");
  gap.feed(noise.data(),noise.size(),30000,40000,true,5000,savegap);
  assert(gap.data.empty());

  haier::Summary summary;
  summary.observe(f); summary.observe(f);
  auto changed=f; changed[18]=4;
  summary.observe(changed);
  assert(summary.frames==3 && summary.repeats==1);
  assert(summary.variable.find("18:4")!=std::string::npos);
  assert(summary.hypotheses.empty());
  assert(haier::display({0x41,0,0x5a},2)=="A.Z");
  // Bounded grouping under noise; never changes the raw input.
  for(int i=1;i<200;i++) summary.observe(std::vector<uint8_t>(i,uint8_t(i)));
  assert(summary.groups.size()==16);
  std::cout << "C++ checksum/parser tests passed\n";
}
