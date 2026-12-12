// In-process log sink for single-threaded unit tests without glog.
// Preserve actual streamed text for test_narrow_stability.cpp.
#pragma once

#include <algorithm>
#include <ctime>
#include <sstream>
#include <vector>

namespace google {
using LogSeverity = int;
struct LogSink {
  virtual ~LogSink() = default;
  virtual void send(LogSeverity, const char *, const char *, int, const ::tm *,
                    const char *, size_t) = 0;
};
inline std::vector<LogSink *> sinks;
inline void AddLogSink(LogSink *sink) { sinks.push_back(sink); }
inline void RemoveLogSink(LogSink *sink) {
  sinks.erase(std::remove(sinks.begin(), sinks.end(), sink), sinks.end());
}
struct TestRecord {
  std::ostringstream value;
  ~TestRecord() {
    if (sinks.empty()) return;
    const auto message = value.str();
    for (auto *sink : sinks)
      sink->send(0, "", "", 0, nullptr, message.data(), message.size());
  }
};
}  // namespace google
#define LOG(level) ::google::TestRecord().value
