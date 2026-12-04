// SPDX-License-Identifier: MIT
#ifndef DSHARE_HPP
#define DSHARE_HPP

#include "dshare.h"
#include <cstddef>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace dshare {

inline const char* status_name(std::int32_t status) {
    switch (status) {
    case DS_OK: return "success";
    case DS_TIMEOUT: return "idle timeout";
    case DS_BUFFER_SMALL: return "receive buffer too small";
    case DS_TOO_LARGE: return "message exceeds configured maximum";
    case DS_CLOSED: return "channel closed";
    case DS_INVALID: return "invalid argument";
    case DS_IO: return "socket I/O failure";
    case DS_UNSUPPORTED: return "unsupported endpoint or transport";
    case DS_PROTOCOL: return "invalid message framing";
    case DS_NOMEM: return "allocation failure";
    default: return "unknown dshare error";
    }
}

class error : public std::runtime_error {
public:
    explicit error(std::int32_t status, std::uint32_t required = 0)
        : std::runtime_error(status_name(status)), status_(status), required_(required) {}
    std::int32_t status() const noexcept { return status_; }
    std::uint32_t required() const noexcept { return required_; }
private:
    std::int32_t status_;
    std::uint32_t required_;
};

// One caller at a time. This move-only owner does not add concurrent access.
class Channel {
public:
    static Channel connect(const std::string& endpoint,
                           std::uint32_t maximum = 1024u * 1024u,
                           std::int32_t timeout_ms = 5000) {
        return Channel(endpoint, DS_CONNECT, maximum, timeout_ms);
    }
    // Accepts one connection; this is not a reusable listening socket.
    static Channel listen(const std::string& endpoint,
                          std::uint32_t maximum = 1024u * 1024u,
                          std::int32_t timeout_ms = 5000) {
        return Channel(endpoint, DS_LISTEN, maximum, timeout_ms);
    }
    ~Channel() { close(); }
    Channel(Channel&& other) noexcept : handle_(other.handle_), maximum_(other.maximum_) {
        other.handle_ = nullptr;
    }
    Channel& operator=(Channel&& other) noexcept {
        if (this != &other) {
            close(); handle_ = other.handle_; maximum_ = other.maximum_;
            other.handle_ = nullptr;
        }
        return *this;
    }
    Channel(const Channel&) = delete;
    Channel& operator=(const Channel&) = delete;

    void close() noexcept { ds_close(handle_); handle_ = nullptr; }
    void send(const void* bytes, std::size_t size, std::int32_t timeout_ms = 5000) {
        check_open();
        if (size > std::numeric_limits<std::uint32_t>::max()) throw error(DS_TOO_LARGE);
        check(ds_send(handle_, bytes, static_cast<std::uint32_t>(size), timeout_ms));
    }
    void send(const std::string& bytes, std::int32_t timeout_ms = 5000) {
        send(bytes.data(), bytes.size(), timeout_ms);
    }
    std::uint32_t recv_into(void* bytes, std::size_t capacity,
                            std::int32_t timeout_ms = 5000) {
        check_open();
        if (capacity > std::numeric_limits<std::uint32_t>::max()) throw error(DS_INVALID);
        std::uint32_t received = 0;
        const std::int32_t status = ds_recv(handle_, bytes,
            static_cast<std::uint32_t>(capacity), &received, timeout_ms);
        if (status != DS_OK) throw error(status, received);
        return received;
    }
    std::vector<std::uint8_t> recv(std::int32_t timeout_ms = 5000) {
        std::vector<std::uint8_t> bytes(maximum_);
        const std::uint32_t received = recv_into(bytes.data(), bytes.size(), timeout_ms);
        bytes.resize(received);
        return bytes;
    }

private:
    Channel(const std::string& endpoint, std::uint32_t role,
            std::uint32_t maximum, std::int32_t timeout_ms)
        : handle_(nullptr), maximum_(maximum) {
        if (endpoint.find('\0') != std::string::npos) throw error(DS_INVALID);
        check(ds_open(endpoint.c_str(), role, maximum, timeout_ms, &handle_));
    }
    static void check(std::int32_t status) { if (status != DS_OK) throw error(status); }
    void check_open() const { if (!handle_) throw error(DS_CLOSED); }
    ds_channel* handle_;
    std::uint32_t maximum_;
};
inline Channel connect(const std::string& endpoint,
                       std::uint32_t maximum = 1024u * 1024u,
                       std::int32_t timeout_ms = 5000) {
    return Channel::connect(endpoint, maximum, timeout_ms);
}
inline Channel listen(const std::string& endpoint,
                      std::uint32_t maximum = 1024u * 1024u,
                      std::int32_t timeout_ms = 5000) {
    return Channel::listen(endpoint, maximum, timeout_ms);
}
} // namespace dshare
#endif
