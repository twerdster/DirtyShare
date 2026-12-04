// SPDX-License-Identifier: MIT
#ifndef DSHARE_SHARED_HPP
#define DSHARE_SHARED_HPP

#include "dshare.hpp"
#include "dshare_shared.h"

namespace dshare {

// Persistent named bytes, not a queue. This move-only owner keeps the C mapping
// open. One caller at a time; open a fresh handle after fork. close() detaches,
// while unlink() explicitly removes the name and is allowed after close().
class SharedBuffer {
public:
    static SharedBuffer create(const std::string& name,
                               std::uint64_t size = 1024u * 1024u,
                               std::int32_t timeout_ms = 5000) {
        return SharedBuffer(name, size, 1, timeout_ms);
    }
    static SharedBuffer open(const std::string& name, std::int32_t timeout_ms = 5000) {
        return SharedBuffer(name, 0, 0, timeout_ms);
    }
    ~SharedBuffer() { close(); }
    SharedBuffer(SharedBuffer&& other) noexcept
        : handle_(other.handle_), name_(std::move(other.name_)) { other.handle_ = nullptr; }
    SharedBuffer& operator=(SharedBuffer&& other) noexcept {
        if (this != &other) {
            close(); handle_ = other.handle_; name_ = std::move(other.name_);
            other.handle_ = nullptr;
        }
        return *this;
    }
    SharedBuffer(const SharedBuffer&) = delete;
    SharedBuffer& operator=(const SharedBuffer&) = delete;

    std::uint64_t size() const { check_open(); return ds_shared_size(handle_); }
    void write(const void* data, std::uint64_t size, std::uint64_t offset = 0,
               std::int32_t timeout_ms = 5000) {
        check_open(); check(ds_shared_write(handle_, offset, data, size, timeout_ms));
    }
    void write(const std::string& bytes, std::uint64_t offset = 0,
               std::int32_t timeout_ms = 5000) {
        write(bytes.data(), bytes.size(), offset, timeout_ms);
    }
    void read_into(void* data, std::uint64_t size, std::uint64_t offset = 0,
                   std::int32_t timeout_ms = 5000) {
        check_open(); check(ds_shared_read(handle_, offset, data, size, timeout_ms));
    }
    void close() noexcept { ds_shared_close(handle_); handle_ = nullptr; }
    void unlink(std::int32_t timeout_ms = 5000) const {
        check(ds_shared_unlink(name_.c_str(), timeout_ms));
    }
private:
    SharedBuffer(const std::string& name, std::uint64_t size, std::uint32_t create,
                 std::int32_t timeout_ms) : handle_(nullptr), name_(name) {
        if (name.find('\0') != std::string::npos) throw error(DS_INVALID);
        check(ds_shared_open(name.c_str(), size, create, timeout_ms, &handle_));
    }
    static void check(std::int32_t status) { if (status != DS_OK) throw error(status); }
    void check_open() const { if (!handle_) throw error(DS_CLOSED); }
    ds_shared_buffer* handle_;
    std::string name_;
};

inline void unlink_shared(const std::string& name, std::int32_t timeout_ms = 5000) {
    if (name.find('\0') != std::string::npos) throw error(DS_INVALID);
    const std::int32_t status = ds_shared_unlink(name.c_str(), timeout_ms);
    if (status != DS_OK) throw error(status);
}

} // namespace dshare
#endif
