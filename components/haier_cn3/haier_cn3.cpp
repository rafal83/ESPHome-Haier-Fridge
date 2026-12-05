#include "haier_cn3.h"
#include "esphome/core/log.h"
#include "esp_timer.h"
#include "esp_random.h"
#include "esp_heap_caps.h"
#include "lwip/sockets.h"
#include <fcntl.h>
#include <unistd.h>
#include <cerrno>
#include <cmath>
#include <algorithm>
#include <new>

namespace esphome::haier_cn3 {
static const char *const TAG = "haier_cn3";
static std::string hex(const ::haier_cn3_protocol::Frame &f) {
  static const char digits[] = "0123456789ABCDEF";
  std::string result;
  for (auto b : f.data) { if (!result.empty()) result += ' '; result += digits[b >> 4]; result += digits[b & 15]; }
  return result;
}
void IRAM_ATTR HaierCN3::interrupt(Input *input) {
  const uint64_t us = esp_timer_get_time();
  const bool level = input->isr_pin.digital_read();
  const uint32_t index = input->edges.fetch_add(1, std::memory_order_relaxed) + 1;
  Edge edge{us, input->lost.load(std::memory_order_relaxed), index, input->channel, level};
  BaseType_t woken = pdFALSE;
  if (xQueueSendFromISR(input->owner->edges_, &edge, &woken) != pdTRUE)
    input->lost.fetch_add(1, std::memory_order_relaxed);
  if (woken) portYIELD_FROM_ISR();
}
void HaierCN3::setup() {
  session_ = esp_random();
  sizes_ = ::haier_cn3_protocol::buffer_sizes(compact_);
  history_.reset(new (std::nothrow) Record[sizes_.history]);
  boot_records_.reset(new (std::nothrow) Record[2 * sizes_.boot_per_channel]);
  raw_history_.reset(new (std::nothrow) RawRecord[sizes_.raw_history]);
  edges_ = xQueueCreate(sizes_.edges, sizeof(Edge));
  frames_ = xQueueCreate(sizes_.frames, sizeof(Record));
  raw_ = xQueueCreate(sizes_.raw, sizeof(RawRecord));
  if (!history_ || !boot_records_ || !raw_history_ || !edges_ || !frames_ || !raw_) {
    ESP_LOGE(TAG, "Insufficient memory for CN3 buffers (%s)", compact_ ? "compact" : "standard");
    mark_failed(); on_shutdown(); return;
  }
  if (xTaskCreate(worker, "haier_cn3_rx", 4096, this, 10, &task_) != pdPASS) {
    mark_failed(); on_shutdown(); return;
  }
  for (uint8_t ch = 0; ch < 2; ++ch) {
    if (!channel_enabled(ch)) continue;
    auto &in = inputs_[ch]; in.owner = this; in.channel = ch;
    in.pin->setup(); in.isr_pin = in.pin->to_isr();
    Edge edge{uint64_t(esp_timer_get_time()), 0, 0, ch, in.pin->digital_read()};
    xQueueSend(edges_, &edge, 0);
    in.pin->attach_interrupt(interrupt, &in, gpio::INTERRUPT_ANY_EDGE);
  }
  if (receiving_) receiving_->publish_state(false);
}
void HaierCN3::worker(void *arg) {
  auto *self = static_cast<HaierCN3 *>(arg);
  ::haier_cn3_protocol::Decoder decoders[2];
  ::haier_cn3_protocol::EdgeBatcher batchers[2];
  uint32_t epochs[2]{};
  bool raw_active = false;
  auto emit_raw = [&](unsigned ch, const ::haier_cn3_protocol::EdgeBlock &block) {
    RawRecord r{block, ++self->sequence_, uint8_t(ch)};
    if (xQueueSend(self->raw_, &r, 0) != pdTRUE) self->raw_queue_lost_.fetch_add(1);
  };
  Edge edge;
  while (true) {
    const bool got = xQueueReceive(self->edges_, &edge, pdMS_TO_TICKS(20)) == pdTRUE;
    const bool requested = self->capture_edges_.load();
    if (requested != raw_active) {
      for (unsigned ch = 0; ch < 2; ++ch) {
        if (!self->channel_enabled(ch)) continue;
        if (requested) batchers[ch].start();
        else batchers[ch].flush([&](const auto &block) { emit_raw(ch, block); });
      }
      raw_active = requested; self->raw_active_.store(raw_active);
    }
    if (raw_active) {
      for (unsigned ch = 0; ch < 2; ++ch)
        if (self->channel_enabled(ch) && uint64_t(esp_timer_get_time()) - batchers[ch].last_us() > 100000)
          batchers[ch].flush([&](const auto &block) { emit_raw(ch, block); });
      if (got) batchers[edge.channel].edge(edge.us, edge.index, edge.epoch, edge.level,
          [&](const auto &block) { emit_raw(edge.channel, block); });
    }
    if (!got) continue;
    const unsigned ch = edge.channel;
    if (epochs[ch] != edge.epoch) { decoders[ch].reset(); epochs[ch] = edge.epoch; }
    decoders[ch].edge(edge.us, edge.level, [&](const ::haier_cn3_protocol::Frame &f) {
      Record r{f, ++self->sequence_, edge.epoch, uint8_t(ch)};
      if (xQueueSend(self->frames_, &r, 0) != pdTRUE) self->queue_lost_.fetch_add(1);
    });
    self->inputs_[ch].fragments.store(decoders[ch].fragments);
    self->inputs_[ch].glitches.store(decoders[ch].glitches);
  }
}
void HaierCN3::consume(const Record &r) {
  const unsigned ch = r.channel;
  if (boot_count_[ch] < sizes_.boot_per_channel)
    boot_records_[ch * sizes_.boot_per_channel + boot_count_[ch]++] = r;
  if (count_ == sizes_.history) { head_ = (head_ + 1) % sizes_.history; --count_; ++history_lost_; }
  history_[(head_ + count_) % sizes_.history] = r; ++count_;
  if (last_[ch]) last_[ch]->publish_state(hex(r.frame));
  if (!r.frame.structure_ok) { ++invalid_[ch]; return; }
  if (!r.frame.checksum_ok) { ++checksums_[ch]; return; }
  ++valid_[ch];
  if (int(ch) != state_channel_ || !::haier_cn3_protocol::mapped(r.frame)) return;
  // Do not republish a backlog as a live appliance state after a stalled main loop.
  if (uint64_t(esp_timer_get_time()) - r.frame.end_us > uint64_t(stale_ms_) * 1000) return;
  have_state_ = true;
  last_state_ms_ = millis() - uint32_t((uint64_t(esp_timer_get_time()) - r.frame.end_us) / 1000);
  const auto &d = r.frame.data;
  if (fridge_) fridge_->publish_state(::haier_cn3_protocol::fridge_code(d[3]) ? float(d[3]) - 1 : NAN);
  if (freezer_) freezer_->publish_state(::haier_cn3_protocol::freezer_code(d[4]) ? float(d[4]) - 30 : NAN);
  if (doors_) doors_->publish_state(d[10] & 1);
  if (auto_) auto_->publish_state(d[8] & 2);
  if (receiving_) receiving_->publish_state(true);
}
void HaierCN3::loop() {
  if (is_failed()) return;
  Record r;
  for (unsigned n = 0; n < 32 && xQueueReceive(frames_, &r, 0) == pdTRUE; ++n) consume(r);
  RawRecord raw;
  for (unsigned n = 0; n < 32 && xQueueReceive(raw_, &raw, 0) == pdTRUE; ++n) {
    if (raw_count_ == sizes_.raw_history) {
      raw_head_ = (raw_head_ + 1) % sizes_.raw_history; --raw_count_; ++raw_history_lost_;
    }
    raw_history_[(raw_head_ + raw_count_) % sizes_.raw_history] = raw; ++raw_count_;
  }
  if (have_state_ && uint32_t(millis() - last_state_ms_) > stale_ms_) {
    have_state_ = false;
    if (fridge_) fridge_->publish_state(NAN);
    if (freezer_) freezer_->publish_state(NAN);
    if (doors_) doors_->invalidate_state();
    if (auto_) auto_->invalidate_state();
    if (receiving_) receiving_->publish_state(false);
  }
  network();
}
double HaierCN3::stat(int ch, int metric) const {
  if (!channel_enabled(ch)) return NAN;
  switch (metric) {
    case 0: return valid_[ch];
    case 1: return invalid_[ch];
    case 2: return checksums_[ch];
    case 3: return inputs_[ch].lost.load();
    case 4: return inputs_[ch].fragments.load();
    case 5: return inputs_[ch].glitches.load();
    case 6: return inputs_[ch].edges.load();
    case 7: return queue_lost_.load();
    case 8: return history_lost_;
    case 9: return raw_queue_lost_.load();
    case 10: return raw_history_lost_;
    case 11: return marker_lost_;
    case 12: return heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    case 13: return heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    default: return NAN;
  }
}
std::string HaierCN3::serialize(const Record &r, bool boot) const {
  return "{\"v\":1,\"kind\":\"pulse_frame\",\"session\":\"" + std::to_string(session_) +
    "\",\"seq\":" + std::to_string(r.seq) + ",\"channel\":" + std::to_string(r.channel) +
    ",\"tap\":\"CN3.D-" + (r.channel == 0 ? "TX" : "RX") + "\",\"generation\":" + std::to_string(r.epoch) +
    ",\"t_us\":" + std::to_string(r.frame.end_us) + ",\"start_us\":" + std::to_string(r.frame.start_us) +
    ",\"profile\":\"hcr3818enpt-cn3\",\"structure_ok\":" + (r.frame.structure_ok ? "true" : "false") +
    ",\"checksum_ok\":" + (r.frame.checksum_ok ? "true" : "false") +
    ",\"glitch_corrected\":" + (r.frame.corrected ? "true" : "false") +
    ",\"capture_dropped\":" + std::to_string(r.epoch) +
    ",\"frame_queue_dropped\":" + std::to_string(queue_lost_.load()) +
    ",\"history_dropped\":" + std::to_string(history_lost_) +
    ",\"boot_replay\":" + (boot ? "true" : "false") + ",\"hex\":\"" + hex(r.frame) + "\"}\n";
}
std::string HaierCN3::serialize_edges(const RawRecord &r) const {
  const auto &b = r.block;
  std::string offsets, levels;
  for (unsigned i = 0; i < b.count; ++i) {
    if (i) offsets += ',';
    offsets += std::to_string(b.offsets[i]);
    levels += (b.levels >> i) & 1 ? '1' : '0';
  }
  return "{\"v\":1,\"kind\":\"pulse_edges\",\"session\":\"" + std::to_string(session_) +
    "\",\"seq\":" + std::to_string(r.seq) + ",\"channel\":" + std::to_string(r.channel) +
    ",\"tap\":\"CN3.D-" + (r.channel == 0 ? "TX" : "RX") +
    "\",\"generation\":" + std::to_string(b.generation) +
    ",\"start_us\":" + std::to_string(b.start_us) + ",\"t_us\":" + std::to_string(b.end_us) +
    ",\"first_edge_index\":" + std::to_string(b.first_index) +
    ",\"capture_dropped\":" + std::to_string(b.capture_dropped) +
    ",\"raw_queue_dropped\":" + std::to_string(raw_queue_lost_.load()) +
    ",\"raw_history_dropped\":" + std::to_string(raw_history_lost_) +
    ",\"offsets_us\":[" + offsets + "],\"levels\":\"" + levels + "\"}\n";
}
std::string HaierCN3::serialize_stats() const {
  return "{\"v\":1,\"kind\":\"stats\",\"session\":\"" + std::to_string(session_) +
    "\",\"channel\":255,\"t_us\":" + std::to_string(esp_timer_get_time()) +
    ",\"raw_capture_requested\":" + (capture_edges_.load() ? "true" : "false") +
    ",\"raw_capture_active\":" + (raw_active_.load() ? "true" : "false") +
    ",\"enabled_channels\":[true," + (channel_enabled(1) ? "true" : "false") +
    "],\"edge_dropped\":[" + std::to_string(inputs_[0].lost.load()) + ',' + std::to_string(inputs_[1].lost.load()) +
    "],\"fragments\":[" + std::to_string(inputs_[0].fragments.load()) + ',' + std::to_string(inputs_[1].fragments.load()) +
    "],\"frame_queue_dropped\":" + std::to_string(queue_lost_.load()) +
    ",\"history_dropped\":" + std::to_string(history_lost_) +
    ",\"raw_queue_dropped\":" + std::to_string(raw_queue_lost_.load()) +
    ",\"raw_history_dropped\":" + std::to_string(raw_history_lost_) +
    ",\"marker_dropped\":" + std::to_string(marker_lost_) +
    ",\"internal_heap_free\":" + std::to_string(heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT)) +
    ",\"internal_heap_minimum\":" + std::to_string(heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT)) + "}\n";
}
static std::string quote_label(const std::string &label) {
  size_t size = std::min(label.size(), size_t(128));
  while (size && size < label.size() && (uint8_t(label[size]) & 0xC0) == 0x80) --size;
  std::string out = "\"";
  const char digits[] = "0123456789abcdef";
  for (size_t i = 0; i < size; ++i) {
    const uint8_t c = label[i];
    if (c == '"' || c == '\\') { out += '\\'; out += char(c); }
    else if (c < 32) { out += "\\u00"; out += digits[c >> 4]; out += digits[c & 15]; }
    else out += char(c);
  }
  return out + '"';
}
void HaierCN3::mark(const std::string &label) {
  if (markers_.size() == 32) { markers_.pop_front(); ++marker_lost_; }
  markers_.push_back("{\"v\":1,\"kind\":\"marker\",\"session\":\"" + std::to_string(session_) +
    "\",\"seq\":" + std::to_string(++sequence_) + ",\"channel\":255,\"t_us\":" +
    std::to_string(esp_timer_get_time()) + ",\"origin\":\"native_api\",\"label\":" + quote_label(label) + "}\n");
}
void HaierCN3::set_capture_edges(bool enabled) {
  if (capture_edges_.exchange(enabled) != enabled)
    mark(enabled ? "raw_capture_start_requested" : "raw_capture_stop_requested");
}
void HaierCN3::close_client() {
  if (client_ >= 0) ::close(client_);
  if (pending_record_) { if (pending_raw_) ++raw_history_lost_; else ++history_lost_; }
  if (pending_marker_) ++marker_lost_;
  client_ = -1; pending_.clear(); sent_ = 0; pending_record_ = pending_raw_ = pending_marker_ = false;
}
void HaierCN3::network() {
  if (server_ < 0) {
    server_ = ::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (server_ < 0) return;
    int yes = 1; setsockopt(server_, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(yes));
    sockaddr_in addr{}; addr.sin_family = AF_INET; addr.sin_addr.s_addr = htonl(INADDR_ANY); addr.sin_port = htons(port_);
    if (::bind(server_, reinterpret_cast<sockaddr *>(&addr), sizeof(addr)) || ::listen(server_, 1) ||
        fcntl(server_, F_SETFL, O_NONBLOCK) < 0) { ::close(server_); server_ = -1; return; }
  }
  if (client_ < 0) {
    client_ = ::accept(server_, nullptr, nullptr);
    if (client_ < 0) return;
    if (fcntl(client_, F_SETFL, O_NONBLOCK) < 0) { close_client(); return; }
    boot_send_ch_ = boot_send_index_ = 0;
    for (unsigned ch = 0; ch < 2; ++ch) boot_send_count_[ch] = boot_count_[ch];
    pending_ = "{\"v\":1,\"kind\":\"hello\",\"session\":\"" + std::to_string(session_) +
      "\",\"timestamp\":\"gpio_isr_monotonic_us\",\"protocol\":\"CN3-pulse-1-3-5ms\","
      "\"raw_edge_capacity\":" + std::to_string(sizes_.raw_history) + ",\"raw_edge_batch_size\":32,"
      "\"buffer_profile\":\"" + (compact_ ? "compact" : "standard") +
      "\",\"channels\":[{\"channel\":0,\"tap\":\"CN3.D-TX\"}" +
      (channel_enabled(1) ? ",{\"channel\":1,\"tap\":\"CN3.D-RX\"}" : "") + "]}\n";
  }
  char ignored[64]; const int got = ::recv(client_, ignored, sizeof(ignored), MSG_DONTWAIT);
  if (got == 0 || (got < 0 && errno != EAGAIN && errno != EWOULDBLOCK)) { close_client(); return; }
  for (unsigned n = 0; n < 16; ++n) {
    if (pending_.empty()) {
      if (!markers_.empty()) {
        pending_ = markers_.front(); markers_.pop_front(); sent_ = 0;
        pending_record_ = false; pending_marker_ = true;
      } else if (uint32_t(millis() - last_stats_ms_) >= 5000) {
        pending_ = serialize_stats(); last_stats_ms_ = millis(); sent_ = 0;
        pending_record_ = false;
      } else {
      while (boot_send_ch_ < 2 && boot_send_index_ >= boot_send_count_[boot_send_ch_]) {
        ++boot_send_ch_; boot_send_index_ = 0;
      }
      if (boot_send_ch_ < 2) {
        pending_ = serialize(boot_records_[boot_send_ch_ * sizes_.boot_per_channel + boot_send_index_++], true);
        pending_record_ = false;  // A disconnect does not erase the boot archive.
      }
      else {
        if (!count_ && !raw_count_) return;
        if (raw_count_ && (prefer_raw_ || !count_)) {
          pending_ = serialize_edges(raw_history_[raw_head_]);
          pending_raw_ = true;
          raw_head_ = (raw_head_ + 1) % sizes_.raw_history; --raw_count_; prefer_raw_ = false;
        } else {
          pending_ = serialize(history_[head_], false);
          pending_raw_ = false;
          head_ = (head_ + 1) % sizes_.history; --count_; prefer_raw_ = true;
        }
        pending_record_ = true;
      }
      sent_ = 0;
      }
    }
    const int size = ::send(client_, pending_.data() + sent_, pending_.size() - sent_, MSG_DONTWAIT);
    if (size < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) return;
    if (size <= 0) { close_client(); return; }
    sent_ += size;
    if (sent_ < pending_.size()) return;
    pending_.clear(); sent_ = 0; pending_record_ = pending_raw_ = pending_marker_ = false;
  }
}
void HaierCN3::dump_config() {
  ESP_LOGCONFIG(TAG, "CN3 passive pulse decoder, HCR3818ENPT / 0061800967");
  LOG_PIN("  D-TX: ", inputs_[0].pin);
  if (channel_enabled(1)) { LOG_PIN("  D-RX: ", inputs_[1].pin); }
  else { ESP_LOGCONFIG(TAG, "  D-RX disabled (D-TX only)"); }
  ESP_LOGCONFIG(TAG, "  Buffers: %s", compact_ ? "compact" : "standard");
  ESP_LOGCONFIG(TAG, "  State channel: %d; TCP: %u; stale: %u ms", state_channel_, port_, unsigned(stale_ms_));
}
void HaierCN3::on_shutdown() {
  for (auto &in : inputs_) if (in.owner && in.pin) in.pin->detach_interrupt();
  if (task_) { vTaskDelete(task_); task_ = nullptr; }
  if (edges_) { vQueueDelete(edges_); edges_ = nullptr; }
  if (frames_) { vQueueDelete(frames_); frames_ = nullptr; }
  if (raw_) { vQueueDelete(raw_); raw_ = nullptr; }
  history_.reset(); boot_records_.reset(); raw_history_.reset();
  close_client();
  if (server_ >= 0) { ::close(server_); server_ = -1; }
}
}  // namespace esphome::haier_cn3
