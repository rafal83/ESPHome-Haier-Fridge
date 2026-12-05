#include "haier_diag.h"
#include "esphome/core/log.h"
#include "driver/gpio.h"
#include "esp_timer.h"
#include "esp_random.h"
#include "esp_heap_caps.h"
#include "lwip/sockets.h"
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <cmath>
#ifdef HAIER_DIAG_EXPERIMENTAL_TX
#include "esp_rom_gpio.h"
#include "soc/gpio_sig_map.h"
#endif

namespace esphome { namespace haier_diag {
static const char *const TAG="haier_diag";
using ScanSample=haier::ScanResult;
struct StatsSample { uint32_t bytes, errors, dropped, overflows, reconfig_discard, event_high, capture_high, control_dropped; uint64_t history_dropped; uint32_t free_heap, largest_heap, minimum_heap; };
static std::string quote(const uint8_t *p,size_t n) {
  std::string s="\""; char b[8];
  for(size_t i=0;i<n;i++) {
    auto c=p[i];
    if(c=='"' || c=='\\') { s+='\\'; s+=char(c); }
    else if(c<32 || c==127) { std::snprintf(b,sizeof(b),"\\u%04x",c); s+=b; }
    else s+=char(c);
  }
  return s+'"';
}
static std::string settings_json(const Settings &s) {
  return "\"baud\":"+std::to_string(s.baud)+",\"bits\":"+std::to_string(s.bits)+
    ",\"parity\":"+std::to_string(s.parity)+",\"stop\":"+std::to_string(s.stop)+
    ",\"inverted\":"+std::to_string(s.inverted);
}
void HaierDiag::enqueue(Record &r) {
  r.seq=sequence_.fetch_add(1);
  if(r.channel<channel_count_) r.capture_dropped=channels_[r.channel].dropped.load();
  if(boot_armed_ && r.channel<channel_count_ && (r.kind==RAW || r.kind==CONFIG || r.kind==ERROR || r.kind==TX)) {
    portENTER_CRITICAL(&boot_mux_);
    auto &used=boot_counts_[r.channel];
    if(used<BOOT_RECORDS) { boot_records_[r.channel*BOOT_RECORDS+used++]=r; boot_count_++; }
    else boot_full_++;
    portEXIT_CRITICAL(&boot_mux_);
  }
  if(!xQueueSend(capture_,&r,0)) {
    if(r.channel<channel_count_) channels_[r.channel].dropped++;
    else control_dropped_++;
  }
  uint32_t used=uxQueueMessagesWaiting(capture_);
  auto old=capture_high_water_.load();
  while(used>old && !capture_high_water_.compare_exchange_weak(old,used)) {}
}
bool HaierDiag::configure(Channel &c,const Settings &s) {
  c.ready=false;
  // Only called by the owning RX task. All bytes flushed here are counted.
  size_t waiting=0;
  uart_get_buffered_data_len(c.port,&waiting);
  c.reconfig_discard+=waiting;
  uart_flush_input(c.port);
  xQueueReset(c.events);
  uart_config_t cfg{};
  cfg.baud_rate=s.baud;
  cfg.data_bits=s.bits==7?UART_DATA_7_BITS:UART_DATA_8_BITS;
  cfg.parity=s.parity==1?UART_PARITY_EVEN:s.parity==2?UART_PARITY_ODD:UART_PARITY_DISABLE;
  cfg.stop_bits=s.stop==2?UART_STOP_BITS_2:UART_STOP_BITS_1;
  cfg.flow_ctrl=UART_HW_FLOWCTRL_DISABLE;
  cfg.source_clk=UART_SCLK_APB;
  auto err=uart_param_config(c.port,&cfg);
  if(err==ESP_OK) err=uart_set_line_inverse(c.port,s.inverted?UART_SIGNAL_RXD_INV:0);
  // IDF timeout units are whole UART symbols, not individual bits. 64 is
  // below the classic ESP32 hardware limit even for 8E2 (12 bits/symbol).
  uint32_t timeout=haier::timeout_symbols(s.baud,s.bits,s.parity,s.stop,gap_us_);
  if(err==ESP_OK) err=uart_set_rx_timeout(c.port,timeout);
  if(err!=ESP_OK) return false;
#if defined(CONFIG_IDF_TARGET_ESP32S3)
  constexpr uint8_t timeout_quantum=1;
#else
  constexpr uint8_t timeout_quantum=8;
#endif
  c.rx_idle_us=haier::idle_estimate_us(s.baud,s.bits,s.parity,s.stop,gap_us_,timeout_quantum);
  c.generation++;
  c.ready=true;
  Record r; r.kind=CONFIG; r.channel=c.index; r.us=esp_timer_get_time();
  r.settings=s; r.generation=c.generation; enqueue(r);
  return true;
}
void HaierDiag::setup() {
  auto fail=[this]() { mark_failed(); on_shutdown(); };
  boot_=esp_random();
  boot_armed_us_=esp_timer_get_time();
  capture_=xQueueCreate(192,sizeof(Record));
  if(!capture_) { fail(); return; }
  for(int i=0;i<channel_count_;i++) {
    auto &c=channels_[i]; c.owner=this; c.index=i; c.port=uart_port_t(i==2?0:i+1);
    c.commands=xQueueCreate(8,sizeof(Command));
    if(!c.commands || uart_is_driver_installed(c.port)) { fail(); return; }
    // Input-only route. TX is not assigned; UART1/2 have no configured output.
    gpio_config_t input{}; input.pin_bit_mask=1ULL<<c.pin; input.mode=GPIO_MODE_INPUT;
    input.pull_up_en=GPIO_PULLUP_DISABLE; input.pull_down_en=GPIO_PULLDOWN_DISABLE;
    if(gpio_config(&input)!=ESP_OK ||
       uart_set_pin(c.port,UART_PIN_NO_CHANGE,c.pin,UART_PIN_NO_CHANGE,UART_PIN_NO_CHANGE)!=ESP_OK) { fail(); return; }
    if(uart_driver_install(c.port,8192,0,64,&c.events,0)!=ESP_OK) { fail(); return; }
    c.owns_driver=true;
    if(uart_set_rx_full_threshold(c.port,64)!=ESP_OK) { fail(); return; }
    // Keep RX away from Wi-Fi on dual-core ESP32 / ESP32-S3.
#if CONFIG_FREERTOS_UNICORE
    constexpr BaseType_t rx_core=0;
#else
    constexpr BaseType_t rx_core=1;
#endif
    if(xTaskCreatePinnedToCore(rx_task,i==0?"haier_rx_a":i==1?"haier_rx_b":"haier_rx_c",5120,&c,18,&c.task,rx_core)!=pdPASS) {
      fail(); return;
    }
  }
  ESP_LOGI(TAG,"RX capture started before networking (%d UARTs)",channel_count_);
}
void HaierDiag::arm_boot_capture() {
  // Archive is independent of main-loop publication and keeps the FIRST bytes.
  portENTER_CRITICAL(&boot_mux_);
  boot_count_=0; boot_counts_.fill(0); boot_armed_us_=esp_timer_get_time(); boot_full_=0;
  boot_armed_=true;
  portEXIT_CRITICAL(&boot_mux_);
  // A new connection will replay the new archive. Do not mix it with an older
  // connection snapshot; raw live capture continues through the history ring.
  boot_send_limit_=boot_send_index_=0;
  mark("boot_capture_armed");
}
bool HaierDiag::capture_ready() const {
  if(is_failed()) return false;
  for(int i=0;i<channel_count_;i++) if(!channels_[i].ready) return false;
  return true;
}
std::string HaierDiag::boot_status() const {
  // Called on the main loop; count itself is copied under the archive mux by
  // network(), while this approximate UI observation never accesses records.
  return std::string(capture_ready()?"ready":"not_ready")+"; first_records="+
    std::to_string(boot_count_.load())+"/"+std::to_string(BOOT_RECORDS*channel_count_)+"; later_not_archived="+std::to_string(boot_full_.load());
}
void HaierDiag::enable_emulation(bool enabled) {
#ifdef HAIER_DIAG_EXPERIMENTAL_TX
  if(emulation_channel_<0 || emulation_channel_>=channel_count_ || emulation_.steps.empty() || tx_pin_<0) {
    mark("emulation_refused_empty_allowlist"); return;
  }
  auto &c=channels_[emulation_channel_];
  Command cmd{uint8_t(enabled?3:4),{}};
  if(!c.commands || !xQueueSend(c.commands,&cmd,0)) control_dropped_++;
#else
  mark(enabled?"emulation_refused_not_compiled_no_tx":"emulation_disabled_no_tx");
#endif
}
#ifdef HAIER_DIAG_EXPERIMENTAL_TX
void HaierDiag::set_emulation(int channel,int tx_pin,uint32_t lifetime_ms,const Settings &settings,bool tx_inverted) {
  emulation_channel_=channel; tx_pin_=tx_pin; emulation_lifetime_ms_=lifetime_ms;
  emulation_settings_=settings; tx_inverted_=tx_inverted;
}
void HaierDiag::add_emulation_step(const std::vector<uint8_t>& trigger,const std::vector<uint8_t>& tx,uint32_t delay_ms) {
  emulation_.steps.push_back({trigger,tx,delay_ms});
}
void HaierDiag::emulation_detach(Channel &c) {
  // Call only after TX FIFO drains; never cut a transmitted validated frame.
  gpio_config_t input{}; input.pin_bit_mask=1ULL<<tx_pin_; input.mode=GPIO_MODE_INPUT;
  gpio_config(&input);
  esp_rom_gpio_connect_out_signal(tx_pin_,SIG_GPIO_OUT_IDX,false,false);
  (void)c; // RX inversion remains untouched when disconnecting TX.
}
#endif
void HaierDiag::rx_task(void *arg) {
  auto &c=*static_cast<Channel*>(arg); auto &o=*c.owner;
  Settings active;
  std::vector<Settings> candidates;
  candidates.push_back(active); candidates.back().inverted=0;
  candidates.push_back(candidates.back()); candidates.back().inverted=1;
  for(auto baud:{9600u,4800u,19200u,38400u,57600u,115200u,2400u,1200u})
    for(auto bits:{8,7}) for(auto parity:{0,1,2}) for(auto stop:{1,2}) for(auto inv:{0,1}) {
      if(baud==9600 && bits==8 && parity==0 && stop==1) continue;
      Settings s; s.baud=baud; s.bits=bits; s.parity=parity; s.stop=stop; s.inverted=inv;
      candidates.push_back(s);
    }
  Settings restore=active;
  size_t candidate=0;
  uint64_t window_start=0; uint32_t base_errors=0;
  haier::ScanEvidence evidence;
#ifdef HAIER_DIAG_EXPERIMENTAL_TX
  bool tx_attached=false;
  uint64_t last_arm=0;
#endif
  auto error_record=[&](const char *name) {
#ifdef HAIER_DIAG_EXPERIMENTAL_TX
    if(c.index==o.emulation_channel_) { o.emulation_.disarm(); o.emulation_active_=false; }
#endif
    Record r; r.kind=ERROR; r.channel=c.index; r.us=esp_timer_get_time();
    r.generation=c.generation; r.settings=active; r.size=std::strlen(name);
    std::memcpy(r.data,name,r.size); o.enqueue(r);
  };
  auto change=[&](const Settings &s) {
    if(o.configure(c,s)) { active=s; return true; }
    c.errors++; error_record("configuration_failed"); return false;
  };
  change(active); // Failure remains observable and a later setting can recover.
  for(;;) {
    Command cmd;
    while(xQueueReceive(c.commands,&cmd,0)) {
#ifdef HAIER_DIAG_EXPERIMENTAL_TX
      if(c.index==o.emulation_channel_) {
        if(cmd.kind==4 || cmd.kind<=2) { o.emulation_.disarm(); o.emulation_active_=false; }
        if(cmd.kind<=2 && tx_attached && uart_wait_tx_done(c.port,0)!=ESP_OK) {
          if(!xQueueSendToFront(c.commands,&cmd,0)) o.control_dropped_++;
          break; // Finish the current exact frame before changing UART format.
        }
        if(cmd.kind<=2 && tx_attached) { o.emulation_detach(c); tx_attached=false; }
        if(cmd.kind==3) {
          const auto &s=o.emulation_settings_;
          uint64_t now=esp_timer_get_time();
          bool match=active.baud==s.baud && active.bits==s.bits && active.parity==s.parity &&
            active.stop==s.stop && active.inverted==s.inverted;
          if(!match || c.scanning || tx_attached || (last_arm && now-last_arm<30000000) || !o.capture_ready()) {
            error_record("emulation_refused_settings_busy_or_cooldown"); continue;
          }
          if(o.emulation_.arm(now,o.emulation_lifetime_ms_)) {
            if(uart_set_line_inverse(c.port,(active.inverted?UART_SIGNAL_RXD_INV:0)|
                 (o.tx_inverted_?UART_SIGNAL_TXD_INV:0))!=ESP_OK ||
               uart_set_pin(c.port,o.tx_pin_,c.pin,UART_PIN_NO_CHANGE,UART_PIN_NO_CHANGE)!=ESP_OK) {
              o.emulation_.disarm(); o.emulation_detach(c); error_record("emulation_pin_error");
            } else { tx_attached=true; last_arm=now; o.emulation_active_=true; o.mark("emulation_armed_validated_sequence"); }
          }
          continue;
        }
      }
#endif
      if(cmd.kind==0) { c.scanning=false; change(cmd.settings); }
      else if(cmd.kind==1) {
        if(!c.scanning) restore=active;
        c.scanning=true; candidate=0; window_start=esp_timer_get_time();
        evidence.reset(); base_errors=c.errors.load();
        change(candidates[0]);
      } else if(cmd.kind==2 && c.scanning) { c.scanning=false; change(restore); }
    }
#ifdef HAIER_DIAG_EXPERIMENTAL_TX
    if(c.index==o.emulation_channel_) {
      uint64_t now=esp_timer_get_time();
      // Only a hardware UART idle boundary can complete an RX trigger. A
      // software timer could mistake a partly filled FIFO for end-of-frame.
      auto frame=o.emulation_.pending(now);
      if(frame && tx_attached && uart_wait_tx_done(c.port,0)==ESP_OK && uxQueueSpacesAvailable(o.capture_)>=4) {
        int n=uart_tx_chars(c.port,reinterpret_cast<const char*>(frame->data()),frame->size());
        Record r; r.kind=TX; r.channel=c.index; r.us=now; r.generation=c.generation; r.settings=active;
        r.size=uint8_t(std::max(0,n)); std::memcpy(r.data,frame->data(),r.size); o.enqueue(r);
        if(size_t(n)!=frame->size()) { o.emulation_.disarm(); error_record("emulation_partial_tx_aborted"); }
        else o.emulation_.sent(now);
      }
      bool sequence_active=o.emulation_.active(now);
      if(tx_attached && !sequence_active && uart_wait_tx_done(c.port,0)==ESP_OK) {
        o.emulation_detach(c); tx_attached=false; o.mark("emulation_disarmed_tx_detached");
      }
      o.emulation_active_=tx_attached;
    }
#endif
    if(c.scanning && uint64_t(esp_timer_get_time())-window_start>=uint64_t(o.dwell_ms_)*1000) {
      auto sample=evidence.finish(c.errors.load()-base_errors);
      Record r; r.kind=SCAN; r.channel=c.index; r.us=esp_timer_get_time();
      r.generation=c.generation; r.settings=active; r.size=sizeof(sample); std::memcpy(r.data,&sample,sizeof(sample)); o.enqueue(r);
      candidate++;
      if(candidate==candidates.size()) { c.scanning=false; change(restore); }
      else {
        change(candidates[candidate]); evidence.reset();
        base_errors=c.errors.load(); window_start=esp_timer_get_time();
      }
    }
    uart_event_t event;
    if(!xQueueReceive(c.events,&event,pdMS_TO_TICKS(10))) continue;
    auto queue_used=uint32_t(uxQueueMessagesWaiting(c.events));
    c.high_water=std::max(c.high_water.load(),queue_used);
    if(queue_used>=63) { c.errors++; error_record("event_queue_near_full"); }
    if(event.type==UART_DATA) {
      size_t remaining=event.size;
      // Timestamp before draining, shared by split portions of this event.
      uint64_t stamp=esp_timer_get_time();
      while(remaining) {
        Record r; r.channel=c.index; r.us=stamp; r.generation=c.generation; r.settings=active;
        int n=uart_read_bytes(c.port,r.data,std::min(remaining,sizeof(r.data)),0);
        if(n<=0) { c.errors++; error_record("event_read_mismatch"); break; }
        remaining-=n; r.size=n; r.timeout=event.timeout_flag && !remaining;
        r.rx_idle_us=event.timeout_flag?c.rx_idle_us:0;
        uint64_t tail_us=uint64_t(remaining)*(1+active.bits+(active.parity?1:0)+active.stop)*1000000/active.baud;
        r.us=stamp>tail_us?stamp-tail_us:0;
        c.bytes+=n;
        if(!c.ready) { c.reconfig_discard+=n; continue; }
#ifdef HAIER_DIAG_EXPERIMENTAL_TX
        if(c.index==o.emulation_channel_ && o.emulation_active_) {
          o.emulation_.receive(r.data,n,r.timeout,r.us);
        }
#endif
        if(c.scanning) evidence.feed(r.data,n,r.timeout);
        o.enqueue(r);
      }
    } else if(event.type==UART_FIFO_OVF || event.type==UART_BUFFER_FULL) {
      c.errors++; c.overflows++; error_record(event.type==UART_FIFO_OVF?"fifo_overflow":"ring_full");
      // Do not silently continue a frame across an unknown hole.
      uart_flush_input(c.port); xQueueReset(c.events);
    } else if(event.type==UART_PARITY_ERR || event.type==UART_FRAME_ERR || event.type==UART_BREAK) {
      c.errors++; error_record(event.type==UART_PARITY_ERR?"parity":event.type==UART_FRAME_ERR?"framing":"break");
    }
  }
}
void HaierDiag::request(int c) {
  if(c<0 || c>=channel_count_ || !channels_[c].commands) return;
  Command cmd{0,channels_[c].desired};
  if(!xQueueSend(channels_[c].commands,&cmd,0)) { control_dropped_++; status_set_warning("Command queue full"); }
}
void HaierDiag::set_baud(int c,uint32_t v) { if(c>=0&&c<channel_count_&&v>=300&&v<=115200) { channels_[c].desired.baud=v; request(c); } }
void HaierDiag::set_bits(int c,int v) { if(c>=0&&c<channel_count_&&(v==7||v==8)) { channels_[c].desired.bits=v; request(c); } }
void HaierDiag::set_parity(int c,int v) { if(c>=0&&c<channel_count_&&v>=0&&v<=2) { channels_[c].desired.parity=v; request(c); } }
void HaierDiag::set_stop(int c,int v) { if(c>=0&&c<channel_count_&&(v==1||v==2)) { channels_[c].desired.stop=v; request(c); } }
void HaierDiag::set_inverted(int c,bool v) { if(c>=0&&c<channel_count_) { channels_[c].desired.inverted=v; request(c); } }
void HaierDiag::scan(int c,bool enabled) {
  if(c<0||c>=channel_count_||!channels_[c].commands) return;
  Command cmd{uint8_t(enabled?1:2),{}};
  if(!xQueueSend(channels_[c].commands,&cmd,0)) control_dropped_++;
}
void HaierDiag::mark(const std::string &label) {
  if(!capture_) return;
  Record r; r.kind=MARKER; r.channel=255; r.us=esp_timer_get_time();
  size_t n=std::min(label.size(),sizeof(r.data));
  // HA supplies UTF-8. Never truncate inside a multibyte character.
  if(n<label.size()) while(n && (uint8_t(label[n])&0xc0)==0x80) n--;
  r.size=n; std::memcpy(r.data,label.data(),r.size); enqueue(r);
}
void HaierDiag::consume(const Record &r) {
  if(r.channel>=channel_count_) return;
  auto &c=channels_[r.channel];
  if(r.kind==CONFIG || (r.kind==RAW && c.seen_generation!=r.generation)) {
    c.summary=haier::Summary{}; c.reference_frames=0; c.reference_crc_ok=0;
    c.wifi_frames=0; c.wifi_valid=0; c.wifi_init=0;
  }
  if(r.kind==CONFIG || r.kind==ERROR || r.capture_dropped!=c.seen_dropped ||
     (r.kind==RAW && c.seen_generation!=r.generation)) {
    c.gap.reset(); c.reference.reset(); c.seen_generation=r.generation;
    c.wifi.reset();
    c.seen_dropped=r.capture_dropped;
  }
  if(r.kind==CONFIG || r.kind==RAW) c.applied=r.settings;
  if(r.kind==SCAN) {
    ScanSample sample; std::memcpy(&sample,r.data,sizeof(sample));
    c.scan_state="candidate "+std::to_string(r.settings.baud)+" score="+std::to_string(sample.score)+" unique="+std::to_string(sample.unique);
  }
  if(r.kind!=RAW) return;
  const auto &s=r.settings;
  uint64_t duration=uint64_t(r.size)*(1+s.bits+(s.parity?1:0)+s.stop)*1000000/s.baud;
  uint64_t end=r.us>r.rx_idle_us?r.us-r.rx_idle_us:0;
  uint64_t first=end>duration?end-duration:0;
  bool boundary=r.timeout && r.rx_idle_us>=gap_us_;
  c.gap.feed(r.data,r.size,first,end,boundary,gap_us_,[&](const std::vector<uint8_t>& f,uint64_t,uint64_t,const char*){c.summary.observe(f);});
  c.reference.feed(r.data,r.size,[&](const std::vector<uint8_t>& f){
    c.reference_frames++;
    if(haier::reference_crc(f)) c.reference_crc_ok++;
  });
  c.wifi.feed(r.data,r.size,[&](const haier::WifiFrame &f) {
    c.wifi_frames++; c.wifi_last_type=f.type;
    if(f.valid()) { c.wifi_valid++; if(f.init_candidate()) c.wifi_init++; }
  });
}
std::string HaierDiag::serialize(const Record &r) const {
  static const char *kinds[]={"raw","config","marker","error","scan","stats","tx","emulation"};
  std::string s="{\"v\":1,\"session\":\""+std::to_string(boot_)+"\",\"seq\":"+std::to_string(r.seq)+
    ",\"t_us\":"+std::to_string(r.us)+",\"kind\":\""+kinds[r.kind]+"\",\"channel\":"+std::to_string(r.channel)+
    ",\"generation\":"+std::to_string(r.generation)+",\"capture_dropped\":"+std::to_string(r.capture_dropped)+","+settings_json(r.settings);
  if(r.kind==RAW || r.kind==TX) {
    s+=",\"timeout\":"+std::to_string(r.timeout)+",\"rx_idle_us\":"+std::to_string(r.rx_idle_us)+",\"hex\":\"";
    char b[3]; for(size_t i=0;i<r.size;i++) { std::snprintf(b,sizeof(b),"%02x",r.data[i]); s+=b; } s+='"';
  } else if(r.kind==SCAN) {
    ScanSample sample; std::memcpy(&sample,r.data,sizeof(sample));
    s+=",\"bytes\":"+std::to_string(sample.bytes)+",\"errors\":"+std::to_string(sample.errors)+
      ",\"unique\":"+std::to_string(sample.unique)+",\"repeated\":"+std::to_string(sample.repeated)+
      ",\"headers\":"+std::to_string(sample.headers)+",\"frames\":"+std::to_string(sample.frames)+",\"score\":"+std::to_string(sample.score);
  } else if(r.kind==STATS) {
    StatsSample a; std::memcpy(&a,r.data,sizeof(a));
    s+=",\"bytes\":"+std::to_string(a.bytes)+",\"errors\":"+std::to_string(a.errors)+
       ",\"dropped\":"+std::to_string(a.dropped)+",\"overflows\":"+std::to_string(a.overflows)+
       ",\"reconfig_discard\":"+std::to_string(a.reconfig_discard)+",\"event_high\":"+std::to_string(a.event_high)+
       ",\"capture_high\":"+std::to_string(a.capture_high)+",\"control_dropped\":"+std::to_string(a.control_dropped)+
       ",\"history_dropped\":"+std::to_string(a.history_dropped)+",\"free_heap\":"+std::to_string(a.free_heap)+
       ",\"largest_heap\":"+std::to_string(a.largest_heap)+",\"minimum_heap\":"+std::to_string(a.minimum_heap);
  } else if(r.kind==MARKER || r.kind==ERROR || r.kind==EMULATION) s+=",\"label\":"+quote(r.data,r.size);
  if(r.channel<channel_count_) s+=",\"uart\":"+std::to_string(int(channels_[r.channel].port))+",\"tap\":"+
    quote(reinterpret_cast<const uint8_t*>(taps_[r.channel].data()),taps_[r.channel].size());
  return s+"}\n";
}
void HaierDiag::close_client() {
  if(client_>=0) ::close(client_);
  client_=-1; pending_.clear(); sent_=0; pending_history_=false;
}
void HaierDiag::network() {
  if(server_<0) {
    server_=::socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);
    if(server_<0) return;
    int yes=1; setsockopt(server_,SOL_SOCKET,SO_REUSEADDR,&yes,sizeof(yes));
    sockaddr_in addr{}; addr.sin_family=AF_INET; addr.sin_addr.s_addr=htonl(INADDR_ANY); addr.sin_port=htons(port_);
    if(::bind(server_,reinterpret_cast<sockaddr*>(&addr),sizeof(addr)) || ::listen(server_,1) ||
       fcntl(server_,F_SETFL,O_NONBLOCK)<0) { ::close(server_); server_=-1; return; }
  }
  if(client_<0) {
    client_=::accept(server_,nullptr,nullptr);
    if(client_<0) return;
    if(fcntl(client_,F_SETFL,O_NONBLOCK)<0) { close_client(); return; }
    uint32_t dropped=0; for(int i=0;i<channel_count_;i++) dropped+=channels_[i].dropped.load();
    portENTER_CRITICAL(&boot_mux_);
    boot_send_index_=0; boot_send_limit_=boot_count_.load();
    boot_send_counts_=boot_counts_;
    portEXIT_CRITICAL(&boot_mux_);
    pending_="{\"v\":1,\"kind\":\"hello\",\"session\":\""+std::to_string(boot_)+
      "\",\"timestamp\":\"uart_event_monotonic_us\",\"capture_dropped\":"+
      std::to_string(dropped)+",\"history_dropped\":"+std::to_string(network_dropped_)+
      ",\"boot_armed_us\":"+std::to_string(boot_armed_us_)+",\"boot_capacity_per_channel\":"+std::to_string(BOOT_RECORDS)+
      ",\"boot_records\":"+std::to_string(boot_send_limit_)+",\"boot_not_retained\":"+std::to_string(boot_full_.load())+
      ",\"capture_ready\":"+(capture_ready()?"true":"false")+",\"channels\":[";
    for(int i=0;i<channel_count_;i++) {
      if(i) pending_+=",";
      pending_+="{\"channel\":"+std::to_string(i)+",\"uart\":"+std::to_string(int(channels_[i].port))+
        ",\"tap\":"+quote(reinterpret_cast<const uint8_t*>(taps_[i].data()),taps_[i].size())+"}";
    }
    pending_+="]}\n";
  }
  // No remote command parser. Input is ignored, EOF/error detects disconnection.
  char ignored[64]; int got=::recv(client_,ignored,sizeof(ignored),MSG_DONTWAIT);
  if(got==0 || (got<0 && errno!=EAGAIN && errno!=EWOULDBLOCK)) {
    if(pending_history_) network_dropped_++;
    close_client(); return;
  }
  for(int i=0;i<16;i++) {
    if(pending_.empty()) {
      if(boot_send_index_<boot_send_limit_) {
        Record archived;
        portENTER_CRITICAL(&boot_mux_);
        size_t offset=boot_send_index_++;
        for(int ch=0;ch<channel_count_;ch++) {
          if(offset<boot_send_counts_[ch]) { archived=boot_records_[ch*BOOT_RECORDS+offset]; break; }
          offset-=boot_send_counts_[ch];
        }
        portEXIT_CRITICAL(&boot_mux_);
        pending_=serialize(archived);
        pending_.insert(pending_.size()-2,",\"boot_replay\":true");
        sent_=0; pending_history_=false;
      } else {
        if(!count_) return;
        pending_=serialize(history_[head_]); sent_=0;
        head_=(head_+1)%HISTORY; count_--; pending_history_=true;
      }
      // Once moved to pending, bytes survive a short send but not a disconnect.
    }
    int n=::send(client_,pending_.data()+sent_,pending_.size()-sent_,MSG_DONTWAIT);
    if(n<0 && (errno==EAGAIN || errno==EWOULDBLOCK)) return;
    if(n<=0) { if(pending_history_) network_dropped_++; close_client(); return; }
    sent_+=n;
    if(sent_==pending_.size()) { pending_.clear(); sent_=0; pending_history_=false; }
    else return;
  }
}
void HaierDiag::loop() {
  if(is_failed() || !capture_) return;
  Record r;
  for(int i=0;i<32 && xQueueReceive(capture_,&r,0);i++) {
    consume(r);
    if(count_==HISTORY) { head_=(head_+1)%HISTORY; count_--; network_dropped_++; }
    history_[(head_+count_)%HISTORY]=r; count_++;
  }
  network();
  // Periodic statistics are independent records in the same TCP stream.
  static uint64_t next_stats=0;
  uint64_t now=esp_timer_get_time();
  if(now>=next_stats) {
    next_stats=now+1000000;
    for(auto &c:channels_) {
      if(!c.gap.data.empty() && now>c.gap.end+gap_us_ && uxQueueMessagesWaiting(capture_)==0)
        c.gap.flush([&](const std::vector<uint8_t>&f,uint64_t,uint64_t,const char*){c.summary.observe(f);},"idle");
    }
    for(int i=0;i<channel_count_;i++) {
      auto &c=channels_[i];
      StatsSample a{c.bytes.load(),c.errors.load(),c.dropped.load(),c.overflows.load(),c.reconfig_discard.load(),
        c.high_water.load(),capture_high_water_.load(),control_dropped_.load(),network_dropped_,
        uint32_t(stat(i,8)),uint32_t(stat(i,9)),uint32_t(stat(i,10))};
      Record stats; stats.kind=STATS; stats.channel=i; stats.us=now; stats.size=sizeof(a);
      std::memcpy(stats.data,&a,sizeof(a)); enqueue(stats);
    }
  }
}
std::string HaierDiag::last(int c,int mode) const { return c>=0&&c<channel_count_?haier::display(channels_[c].summary.latest,mode):""; }
std::string HaierDiag::analysis(int c) const {
  if(c<0||c>=channel_count_) return "";
  const auto &channel=channels_[c];
  const auto &a=channel.summary;
  return "frames="+std::to_string(a.frames)+" repeats="+std::to_string(a.repeats)+" A5_crc="+
    std::to_string(channel.reference_crc_ok)+"/"+std::to_string(channel.reference_frames)+" variable="+a.variable+" checksum?="+a.hypotheses;
}
std::string HaierDiag::status(int c) const {
  if(c<0||c>=channel_count_) return "";
  const auto &a=channels_[c];
  return std::string(a.scanning?"scanning; ":"manual; ")+settings_json(a.applied)+"; "+a.scan_state+" history="+std::to_string(count_)+
    " queue_high="+std::to_string(capture_high_water_.load())+" control_dropped="+std::to_string(control_dropped_.load());
}
std::string HaierDiag::protocols(int c) const {
  if(c<0 || c>=channel_count_) return "unconfigured";
  const auto &a=channels_[c];
  if(a.bytes==0) return "silence non concluant; interface state unknown";
  return taps_[c]+"; FF-FF valid="+std::to_string(a.wifi_valid)+"/"+std::to_string(a.wifi_frames)+
    "; init_candidates="+std::to_string(a.wifi_init)+"; last_type="+std::to_string(a.wifi_last_type)+
    "; fridge protocol unvalidated";
}
double HaierDiag::stat(int c,int m) const {
  if(c<0||c>=channel_count_) return 0;
  const auto &a=channels_[c];
  switch(m) {
    case 0:return a.bytes.load(); case 1:return a.errors.load(); case 2:return a.dropped.load();
    case 3:return a.overflows.load(); case 4:return network_dropped_; case 5:return a.reconfig_discard.load();
    case 6:return a.high_water.load(); case 7:return capture_high_water_.load(); default:return 0;
    case 8:return heap_caps_get_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT);
    case 9:return heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT);
    case 10:return heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT);
  }
}
void HaierDiag::on_shutdown() {
  for(auto &c:channels_) if(c.task) { vTaskDelete(c.task); c.task=nullptr; }
#ifdef HAIER_DIAG_EXPERIMENTAL_TX
  if(tx_pin_>=0) {
    gpio_config_t input{}; input.pin_bit_mask=1ULL<<tx_pin_; input.mode=GPIO_MODE_INPUT;
    gpio_config(&input); esp_rom_gpio_connect_out_signal(tx_pin_,SIG_GPIO_OUT_IDX,false,false);
  }
#endif
  for(auto &c:channels_) {
    if(c.owns_driver) { uart_driver_delete(c.port); c.owns_driver=false; c.events=nullptr; }
    if(c.commands) { vQueueDelete(c.commands); c.commands=nullptr; }
  }
  if(capture_) { vQueueDelete(capture_); capture_=nullptr; }
  close_client(); if(server_>=0) { ::close(server_); server_=-1; }
}
} }
