#pragma once

#include "engine.hpp"

#include <iosfwd>
#include <optional>
#include <span>

struct sqlite3;

namespace ledger {

struct CommitProfile {
    std::uint64_t apply_us{};
    std::uint64_t commit_us{};
};

struct LogPosition {
    std::string identity;
    std::uint64_t generation;
    std::uint64_t offset;
};

struct StoreCounts {
    std::uint64_t events;
    std::uint64_t campaigns;
    std::uint64_t buckets;
};

class DiskIndex {
public:
    explicit DiskIndex(const std::string& path);
    ~DiskIndex();
    DiskIndex(const DiskIndex&) = delete;
    DiskIndex& operator=(const DiskIndex&) = delete;

    std::optional<LogPosition> position() const;
    void initialize(const LogPosition& position);
    Decision classify(const Record& record) const;
    Counts query(const std::string& campaign, std::int64_t start, std::int64_t end) const;
    void commit(std::span<const Record> records, const LogPosition& position, CommitProfile* profile = nullptr);
    StoreCounts counts() const;
    void export_events(std::ostream& output) const;
    void export_buckets(std::ostream& output) const;

private:
    sqlite3* db_{};
};

void write_event(std::ostream& output, const Record& record);
void write_bucket(std::ostream& output, std::string_view campaign, std::int64_t start, const Counts& counts);

} // namespace ledger
