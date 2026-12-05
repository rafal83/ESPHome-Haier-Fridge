#pragma once
#include "pulse_decoder.h"
#include "edge_capture.h"
#include "buffers.h"
#include "esphome/core/component.h"
#include "esphome/core/gpio.h"
#include "esphome/components/sensor/sensor.h"
#include "esphome/components/binary_sensor/binary_sensor.h"
#include "esphome/components/text_sensor/text_sensor.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include <atomic>
#include <string>
#include <deque>
#include <memory>

namespace esphome::haier_cn3 {
class HaierCN3 : public Component {
 public:
  void set_pin(int ch, InternalGPIOPin *pin) { inputs_[ch].pin = pin; }
  void set_state_channel(int ch) { state_channel_ = ch; }
  void set_compact_buffers(bool compact) { compact_ = compact; }
  bool channel_enabled(int ch) const { return ch >= 0 && ch < 2 && inputs_[ch].pin; }
  void set_port(uint16_t port) { port_ = port; }
  void set_stale_timeout(uint32_t ms) { stale_ms_ = ms; }
  void set_fridge_setpoint(sensor::Sensor *s) { fridge_ = s; }
  void set_freezer_setpoint(sensor::Sensor *s) { freezer_ = s; }
  void set_upper_doors(binary_sensor::BinarySensor *s) { doors_ = s; }
  void set_auto_set(binary_sensor::BinarySensor *s) { auto_ = s; }
  void set_receiving(binary_sensor::BinarySensor *s) { receiving_ = s; }
  void set_last(int ch, text_sensor::TextSensor *s) { last_[ch] = s; }
  void setup() override;
  void loop() override;
  void dump_config() override;
  void on_shutdown() override;
  float get_setup_priority() const override { return setup_priority::HARDWARE; }
  double stat(int ch, int metric) const;
  void set_capture_edges(bool enabled);
  bool capturing_edges() const { return raw_active_.load(); }
  void mark(const std::string &label);
 protected:
  struct Edge { uint64_t us; uint32_t epoch, index; uint8_t channel; bool level; };
  struct Input {
    HaierCN3 *owner{};
    InternalGPIOPin *pin{};
    ISRInternalGPIOPin isr_pin;
    uint8_t channel{};
    std::atomic<uint32_t> edges{0}, lost{0}, fragments{0}, glitches{0};
  };
  struct Record { ::haier_cn3_protocol::Frame frame; uint32_t seq{}, epoch{}; uint8_t channel{}; };
  struct RawRecord { ::haier_cn3_protocol::EdgeBlock block; uint32_t seq{}; uint8_t channel{}; };
  static void IRAM_ATTR interrupt(Input *input);
  static void worker(void *arg);
  void consume(const Record &r);
  void network();
  void close_client();
  std::string serialize(const Record &r, bool boot) const;
  std::string serialize_edges(const RawRecord &r) const;
  std::string serialize_stats() const;
  Input inputs_[2];
  QueueHandle_t edges_{}, frames_{}, raw_{};
  TaskHandle_t task_{};
  std::atomic<uint32_t> queue_lost_{0};
  std::atomic<uint32_t> raw_queue_lost_{0}, sequence_{0};
  std::atomic<bool> capture_edges_{false}, raw_active_{false};
  uint32_t valid_[2]{}, invalid_[2]{}, checksums_[2]{};
  uint32_t last_state_ms_{}, stale_ms_{10000};
  bool have_state_{};
  int state_channel_{};
  sensor::Sensor *fridge_{}, *freezer_{};
  binary_sensor::BinarySensor *doors_{}, *auto_{}, *receiving_{};
  text_sensor::TextSensor *last_[2]{};
  bool compact_{true};
  ::haier_cn3_protocol::BufferSizes sizes_{::haier_cn3_protocol::buffer_sizes(true)};
  std::unique_ptr<Record[]> history_, boot_records_;
  size_t boot_count_[2]{}, boot_send_count_[2]{}, boot_send_ch_{}, boot_send_index_{};
  size_t head_{}, count_{};
  uint32_t history_lost_{}, session_{};
  uint16_t port_{6638};
  int server_{-1}, client_{-1};
  std::string pending_;
  size_t sent_{};
  bool pending_record_{};
  bool pending_raw_{}, pending_marker_{};
  std::unique_ptr<RawRecord[]> raw_history_;
  size_t raw_head_{}, raw_count_{};
  uint32_t raw_history_lost_{}, marker_lost_{}, last_stats_ms_{};
  bool prefer_raw_{true};
  std::deque<std::string> markers_;
};
}  // namespace esphome::haier_cn3
