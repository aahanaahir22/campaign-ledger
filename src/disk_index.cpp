#include "disk_index.hpp"

#include <chrono>
#include <limits>
#include <ostream>
#include <stdexcept>
#include <sqlite3.h>

namespace ledger {
namespace {
using Clock = std::chrono::steady_clock;
std::uint64_t since(Clock::time_point start) {
    return static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::microseconds>(
        Clock::now() - start).count());
}


[[noreturn]] void sql_error(sqlite3* db) {
    throw std::runtime_error(std::string("disk index: ") + sqlite3_errmsg(db));
}

void execute(sqlite3* db, const char* sql) {
    if (sqlite3_exec(db, sql, nullptr, nullptr, nullptr) != SQLITE_OK) sql_error(db);
}

class Statement {
public:
    Statement(sqlite3* db, const char* sql) : db_(db) {
        if (sqlite3_prepare_v2(db, sql, -1, &statement_, nullptr) != SQLITE_OK) sql_error(db);
    }
    ~Statement() { sqlite3_finalize(statement_); }
    Statement(const Statement&) = delete;
    Statement& operator=(const Statement&) = delete;

    void bytes(int index, std::string_view value) {
        if (sqlite3_bind_blob64(statement_, index, value.data(), value.size(), SQLITE_TRANSIENT) != SQLITE_OK) sql_error(db_);
    }
    void integer(int index, std::int64_t value) {
        if (sqlite3_bind_int64(statement_, index, value) != SQLITE_OK) sql_error(db_);
    }
    bool row() {
        const int result = sqlite3_step(statement_);
        if (result == SQLITE_ROW) return true;
        if (result != SQLITE_DONE) sql_error(db_);
        return false;
    }
    void run() {
        if (row()) throw std::runtime_error("unexpected row from disk index write");
        if (sqlite3_reset(statement_) != SQLITE_OK) sql_error(db_);
    }
    std::int64_t value(int index) const {
        if (sqlite3_column_type(statement_, index) != SQLITE_INTEGER) {
            throw std::runtime_error("noninteger value in disk index");
        }
        return sqlite3_column_int64(statement_, index);
    }
    std::string blob(int index) const {
        const auto* bytes = static_cast<const char*>(sqlite3_column_blob(statement_, index));
        const auto size = sqlite3_column_bytes(statement_, index);
        if (bytes == nullptr || size == 0) throw std::runtime_error("empty ID in disk index");
        return std::string(bytes, static_cast<std::size_t>(size));
    }

private:
    sqlite3* db_;
    sqlite3_stmt* statement_{};
};

std::int64_t signed_position(std::uint64_t value) {
    if (value > static_cast<std::uint64_t>(std::numeric_limits<std::int64_t>::max())) {
        throw std::runtime_error("WAL position exceeds disk index integer range");
    }
    return static_cast<std::int64_t>(value);
}

std::uint64_t count(std::int64_t value) {
    if (value < 0) throw std::runtime_error("negative position or aggregate in disk index");
    return static_cast<std::uint64_t>(value);
}

} // namespace

DiskIndex::DiskIndex(const std::string& path) {
    const int code = sqlite3_open_v2(path.c_str(), &db_, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_FULLMUTEX | SQLITE_OPEN_NOFOLLOW, nullptr);
    try {
        if (code != SQLITE_OK) sql_error(db_);
        execute(db_, "PRAGMA journal_mode=DELETE; PRAGMA synchronous=EXTRA; PRAGMA cache_size=-8192;"
                     "PRAGMA mmap_size=0; PRAGMA temp_store=FILE; PRAGMA trusted_schema=OFF;"
                     "CREATE TABLE IF NOT EXISTS position(id INTEGER PRIMARY KEY CHECK(id=1),"
                     "identity BLOB NOT NULL CHECK(length(identity)=16), generation INTEGER NOT NULL,"
                     "offset INTEGER NOT NULL) STRICT;"
                     "CREATE TABLE IF NOT EXISTS events(id BLOB PRIMARY KEY, campaign BLOB NOT NULL,"
                     "type INTEGER NOT NULL CHECK(type BETWEEN 0 AND 2), ts INTEGER NOT NULL) STRICT, WITHOUT ROWID;"
                     "CREATE TABLE IF NOT EXISTS buckets(campaign BLOB NOT NULL, minute INTEGER NOT NULL,"
                     "type INTEGER NOT NULL CHECK(type BETWEEN 0 AND 2), count INTEGER NOT NULL CHECK(count>0),"
                     "PRIMARY KEY(campaign,minute,type)) STRICT, WITHOUT ROWID;");
    } catch (...) {
        sqlite3_close(db_);
        throw;
    }
}

DiskIndex::~DiskIndex() { sqlite3_close(db_); }

std::optional<LogPosition> DiskIndex::position() const {
    Statement select(db_, "SELECT identity,generation,offset FROM position WHERE id=1");
    if (!select.row()) return std::nullopt;
    return LogPosition{select.blob(0), count(select.value(1)), count(select.value(2))};
}

void DiskIndex::initialize(const LogPosition& pos) {
    Statement insert(db_, "INSERT INTO position(id,identity,generation,offset) VALUES(1,?1,?2,?3)");
    insert.bytes(1, pos.identity);
    insert.integer(2, signed_position(pos.generation));
    insert.integer(3, signed_position(pos.offset));
    insert.run();
}

Decision DiskIndex::classify(const Record& record) const {
    Statement select(db_, "SELECT campaign,type,ts FROM events WHERE id=?1");
    select.bytes(1, record.id);
    if (!select.row()) return Decision::accepted;
    return select.blob(0) == record.event.campaign &&
           select.value(1) == static_cast<std::int64_t>(record.event.type) &&
           select.value(2) == record.event.time ? Decision::duplicate : Decision::conflict;
}

Counts DiskIndex::query(const std::string& campaign, std::int64_t start, std::int64_t end) const {
    validate_query(campaign, start, end);
    Statement select(db_, "SELECT type,count FROM buckets WHERE campaign=?1 AND minute>=?2 AND minute<?3");
    select.bytes(1, campaign);
    select.integer(2, start);
    select.integer(3, end);
    Counts counts{};
    while (select.row()) {
        const auto type = count(select.value(0));
        const auto delta = count(select.value(1));
        auto& total = counts.at(static_cast<std::size_t>(type));
        if (total > std::numeric_limits<std::uint64_t>::max() - delta) {
            throw std::overflow_error("campaign count exceeds supported range");
        }
        total += delta;
    }
    return counts;
}

void DiskIndex::commit(std::span<const Record> records, const LogPosition& pos, CommitProfile* profile) {
    const auto start = profile ? Clock::now() : Clock::time_point{};
    execute(db_, "BEGIN IMMEDIATE");
    try {
        Statement event(db_, "INSERT INTO events(id,campaign,type,ts) VALUES(?1,?2,?3,?4)");
        Statement bucket(db_, "INSERT INTO buckets(campaign,minute,type,count) VALUES(?1,?2,?3,1)"
                              " ON CONFLICT(campaign,minute,type) DO UPDATE SET count=count+1");
        for (const auto& record : records) {
            event.bytes(1, record.id);
            event.bytes(2, record.event.campaign);
            event.integer(3, static_cast<std::int64_t>(record.event.type));
            event.integer(4, record.event.time);
            event.run();
            bucket.bytes(1, record.event.campaign);
            bucket.integer(2, bucket_start(record.event.time));
            bucket.integer(3, static_cast<std::int64_t>(record.event.type));
            bucket.run();
        }
        Statement position(db_, "UPDATE position SET generation=?1,offset=?2 WHERE id=1 AND identity=?3");
        position.integer(1, signed_position(pos.generation));
        position.integer(2, signed_position(pos.offset));
        position.bytes(3, pos.identity);
        position.run();
        if (sqlite3_changes(db_) != 1) throw std::runtime_error("missing or mismatched disk index identity");
        if (profile) profile->apply_us = since(start);
        const auto commit_start = profile ? Clock::now() : Clock::time_point{};
        execute(db_, "COMMIT");
        if (profile) profile->commit_us = since(commit_start);
    } catch (...) {
        sqlite3_exec(db_, "ROLLBACK", nullptr, nullptr, nullptr);
        throw;
    }
}

StoreCounts DiskIndex::counts() const {
    Statement select(db_, "SELECT (SELECT count(*) FROM events),"
                          "(SELECT count(*) FROM (SELECT DISTINCT campaign FROM buckets)),"
                          "(SELECT count(*) FROM (SELECT DISTINCT campaign,minute FROM buckets))");
    if (!select.row()) throw std::runtime_error("missing store counts");
    return {count(select.value(0)), count(select.value(1)), count(select.value(2))};
}

void write_event(std::ostream& output, const Record& record) {
    constexpr std::array types{"impression", "click", "conversion"};
    output << nlohmann::json{{"event_id", record.id}, {"campaign_id", record.event.campaign},
                             {"event_time_ms", record.event.time},
                             {"event_type", types.at(static_cast<std::size_t>(record.event.type))}}.dump() << '\n';
    if (!output) throw std::runtime_error("write event export failed");
}

void DiskIndex::export_events(std::ostream& output) const {
    Statement select(db_, "SELECT id,campaign,type,ts FROM events ORDER BY id");
    while (select.row()) {
        write_event(output, {select.blob(0), {select.blob(1), static_cast<Type>(select.value(2)), select.value(3)}});
    }
}

void write_bucket(std::ostream& output, std::string_view campaign, std::int64_t start, const Counts& counts) {
    output << nlohmann::json::array({campaign, start, counts}).dump() << '\n';
    if (!output) throw std::runtime_error("write bucket export failed");
}

void DiskIndex::export_buckets(std::ostream& output) const {
    Statement select(db_, "SELECT campaign,minute,type,count FROM buckets ORDER BY campaign,minute,type");
    std::string campaign;
    std::int64_t start{};
    Counts counts{};
    while (select.row()) {
        const auto next_campaign = select.blob(0);
        const auto next_start = select.value(1);
        if (campaign != next_campaign || start != next_start) {
            if (!campaign.empty()) write_bucket(output, campaign, start, counts);
            campaign = next_campaign;
            start = next_start;
            counts = {};
        }
        counts.at(static_cast<std::size_t>(select.value(2))) = count(select.value(3));
    }
    if (!campaign.empty()) write_bucket(output, campaign, start, counts);
}

} // namespace ledger
