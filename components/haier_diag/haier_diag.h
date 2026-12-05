#pragma once
#include "esphome/core/component.h"
#include "protocol.h"
#include "emulation.h"
#include "wifi_protocol.h"
#include <atomic>
#include <array>
#include "driver/uart.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"

namespace esphome { namespace haier_diag {
struct Settings {
  uint32_t baud{9600};
  uint8_t bits{8}, parity{0}, stop{1}, inverted{0};
};
enum Kind : uint8_t { RAW, CONFIG, MARKER, ERROR, SCAN, STATS, TX, EMULATION };
struct Record {
  uint64_t seq{0}, us{0};
  uint32_t generation{0};
  uint32_t capture_dropped{0};
  uint32_t rx_idle_us{0};
  uint8_t kind{RAW}, channel{0}, size{0}, timeout{0};
  Settings settings;
  uint8_t data[128]{};
};
struct Command { uint8_t kind; Settings settings; };
class HaierDiag;
struct Channel {
  HaierDiag *owner{nullptr};
  int index{0}, pin{0};
  uart_port_t port{UART_NUM_1};
  QueueHandle_t events{nullptr}, commands{nullptr};
  TaskHandle_t task{nullptr};
  bool owns_driver{false};
  Settings desired;
  std::atomic<uint32_t> bytes{0}, errors{0}, dropped{0}, overflows{0}, reconfig_discard{0};
  std::atomic<uint32_t> high_water{0};
  uint32_t generation{0};
  uint32_t rx_idle_us{0};
  haier::GapFramer gap;
  haier::ReferenceFramer reference;
  haier::Summary summary;
  haier::WifiFramer wifi;
  uint64_t wifi_frames{0}, wifi_valid{0}, wifi_init{0};
  uint8_t wifi_last_type{0};
  uint64_t reference_frames{0}, reference_crc_ok{0};
  uint32_t seen_generation{0};
  uint32_t seen_dropped{0};
  Settings applied;
  std::atomic<bool> scanning{false};
  std::atomic<bool> ready{false};
  std::string scan_state{"idle"};
};

class HaierDiag : public Component {
 public:
  void set_pins(int a,int b) { channels_[0].pin=a; channels_[1].pin=b; }
  void set_third_pin(int pin) { channels_[2].pin=pin; channel_count_=3; }
  void set_tap(int c,const std::string &tap) { if(c>=0 && c<3) taps_[c]=tap; }
  void set_port(uint16_t port) { port_=port; }
  void set_gap_us(uint32_t us) { gap_us_=us; }
  void set_scan_dwell_ms(uint32_t ms) { dwell_ms_=ms; }
  void setup() override;
  void loop() override;
  void on_shutdown() override;
  float get_setup_priority() const override { return setup_priority::HARDWARE; }
  void arm_boot_capture();
  bool capture_ready() const;
  std::string boot_status() const;
  void enable_emulation(bool enabled);
  bool emulation_active() const { return emulation_active_.load(); }
#ifdef HAIER_DIAG_EXPERIMENTAL_TX
  void set_emulation(int channel,int tx_pin,uint32_t lifetime_ms,const Settings &settings,bool tx_inverted);
  void add_emulation_step(const std::vector<uint8_t>& trigger,const std::vector<uint8_t>& tx,uint32_t delay_ms);
#endif
  void set_baud(int c,uint32_t v);
  void set_bits(int c,int v);
  void set_parity(int c,int v);
  void set_stop(int c,int v);
  void set_inverted(int c,bool v);
  void scan(int c,bool enabled);
  void mark(const std::string &label);
  std::string last(int c,int mode) const;
  std::string analysis(int c) const;
  std::string status(int c) const;
  std::string protocols(int c) const;
  double stat(int c,int metric) const;
  void enqueue(Record &r);
 protected:
  static void rx_task(void *arg);
  bool configure(Channel &c,const Settings &s);
  void request(int c);
  void consume(const Record &r);
  std::string serialize(const Record &r) const;
  void network();
  void close_client();
  std::array<Channel,3> channels_;
  int channel_count_{2};
  std::array<std::string,3> taps_{{"unassigned.A","unassigned.B","unassigned.C"}};
  QueueHandle_t capture_{nullptr};
  std::atomic<uint32_t> sequence_{0};
  std::atomic<uint32_t> capture_high_water_{0};
  std::atomic<uint32_t> control_dropped_{0};
  uint64_t network_dropped_{0};
  // Fixed ring of raw records: no per-record heap allocation in the history.
  static constexpr size_t HISTORY=256;
  std::array<Record,HISTORY> history_{};
  size_t head_{0}, count_{0};
  // First records survive normal history overwrite and delayed Wi-Fi startup.
  static constexpr size_t BOOT_RECORDS=32;  // Per channel: a busy CN3 cannot starve CN9.
  std::array<Record,BOOT_RECORDS*3> boot_records_{};
  std::array<size_t,3> boot_counts_{}, boot_send_counts_{};
  std::atomic<size_t> boot_count_{0};
  size_t boot_send_index_{0}, boot_send_limit_{0};
  uint64_t boot_armed_us_{0};
  portMUX_TYPE boot_mux_=portMUX_INITIALIZER_UNLOCKED;
  std::atomic<bool> boot_armed_{true};
  std::atomic<uint32_t> boot_full_{0};
  std::atomic<bool> emulation_active_{false};
#ifdef HAIER_DIAG_EXPERIMENTAL_TX
  haier::EmulationSequence emulation_;
  Settings emulation_settings_;
  int emulation_channel_{-1}, tx_pin_{-1};
  bool tx_inverted_{false};
  uint32_t emulation_lifetime_ms_{10000};
  void emulation_detach(Channel &c);
#endif
  uint16_t port_{6638};
  uint32_t gap_us_{5000}, dwell_ms_{10000};
  int server_{-1}, client_{-1};
  uint32_t boot_{0};
  std::string pending_;
  size_t sent_{0};
  bool pending_history_{false};
};
} }
