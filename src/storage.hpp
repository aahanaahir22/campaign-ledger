#pragma once

#include "disk_index.hpp"

#include <filesystem>
#include <memory>
#include <vector>
#include <string>

namespace ledger {

class File {
public:
    explicit File(int fd) : fd_(fd) {}
    ~File();
    File(const File&) = delete;
    File& operator=(const File&) = delete;
    int get() const { return fd_; }

private:
    int fd_;
};

class Storage {
public:
    explicit Storage(const std::filesystem::path& path, bool initialize_disk = false);
    Storage(const Storage&) = delete;
    Storage& operator=(const Storage&) = delete;

    Decision classify(const Record& record) const;
    void apply_before_sync(Record record);
    void publish_committed(std::vector<Record>& records, CommitProfile* profile = nullptr);
    void publish_committed(CommitProfile* profile = nullptr);
    Counts query(const std::string& campaign, std::int64_t start, std::int64_t end) const;
    StoreCounts counts() const;
    void export_events(std::ostream& output) const;
    void export_buckets(std::ostream& output) const;
    bool disk_backed() const { return static_cast<bool>(disk_); }
    std::uint64_t initial_log_bytes() const { return disk_ ? 32 : 24; }
    bool has_disk_headroom(std::uint64_t append_bytes, std::size_t records, std::uint64_t reserve) const;
    std::uint64_t index_bytes() const;
    std::uint64_t reclaimed_bytes() const { return reclaimed_; }
    void append(const Record& record);
    static std::uint64_t frame_bytes(const Record& record);
    void sync();
    void checkpoint();
    std::uint64_t log_bytes() const { return position_; }
    std::uint64_t replayed() const { return replayed_; }
    std::uint64_t tail_bytes_removed() const { return repaired_; }

private:
    bool load_checkpoint(std::uint64_t log_size);
    void recover();
    void open_disk();
    void recover_disk();
    void rotate_segment();
    void remove_retired(std::uint64_t generation);

    File directory_;
    std::unique_ptr<File> log_;
    State state;
    std::unique_ptr<DiskIndex> disk_;
    std::uint64_t generation_{};
    std::uint64_t reclaimed_{};
    std::vector<Record> pending_;
    std::unordered_map<std::string, std::size_t> pending_positions_;
    std::string identity_;
    std::uint64_t position_{};
    std::uint64_t replayed_{};
    std::uint64_t repaired_{};
    bool directory_synced_{};
};

void fault_point(std::string_view name);

} // namespace ledger
