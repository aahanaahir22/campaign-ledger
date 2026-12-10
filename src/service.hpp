#pragma once

#include "storage.hpp"

#include <atomic>
#include <chrono>
#include <mutex>
#include <shared_mutex>

namespace ledger {

using Clock = std::chrono::steady_clock;
constexpr std::size_t http_body_limit = 1U << 20;
constexpr std::size_t http_line_limit = 1000;

void log_event(nlohmann::json entry);
std::uint64_t elapsed_us(Clock::time_point from);

struct IngestProfile {
    std::uint64_t writer_wait_us{}, classification_us{}, wal_append_us{}, wal_sync_us{};
    std::uint64_t view_wait_us{}, publish_us{}, rollover_us{}, response_us{};
    bool duplicate_only{};
    CommitProfile index;
};

class Service {
public:
    Service(const std::filesystem::path& path, std::uint64_t wal_limit, bool serialize_reads, bool initialize_disk, std::uint64_t disk_reserve);
    nlohmann::json ingest(std::string_view body, int& status, IngestProfile* profile = nullptr);
    nlohmann::json query(const std::string& campaign, std::int64_t start, std::int64_t end) const;
    std::string metrics() const;
    void checkpoint();

    bool readable() const { return healthy_.load(); }
    bool ready() const { return healthy_.load() && (storage_.disk_backed() ? limit_ > storage_.initial_log_bytes() : wal_bytes_.load() < limit_); }

private:
    mutable std::mutex writer_;
    mutable std::shared_mutex readers_;
    const Clock::time_point opened_{Clock::now()};
    Storage storage_;
    std::atomic_bool healthy_{true};
    const std::uint64_t limit_;
    const bool serialize_reads_;
    const std::uint64_t disk_reserve_;
    const std::uint64_t recovery_us_;
    std::atomic_uint64_t wal_bytes_;
    std::atomic_uint64_t accepted_{0};
    std::atomic_uint64_t duplicate_{0};
    std::atomic_uint64_t conflicts_{0};
    std::atomic_uint64_t invalid_{0};
    std::atomic_uint64_t sync_us_{0};
    std::atomic_uint64_t sync_count_{0};
    mutable std::atomic_uint64_t query_wait_us_{0};
    std::atomic_uint64_t checkpoints_{0};
    std::atomic_uint64_t reclaimed_bytes_{0};
    std::atomic_uint64_t index_bytes_;
};

} // namespace ledger
