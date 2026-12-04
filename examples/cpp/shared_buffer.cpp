// SPDX-License-Identifier: MIT
#include "dshare_shared.hpp"
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <limits>
#include <string>
#include <vector>

static std::uint64_t number(const char* text) {
    const std::string value(text);
    if (value.empty() || value.find_first_not_of("0123456789") != std::string::npos)
        throw std::invalid_argument("expected a decimal byte count or offset");
    std::size_t consumed = 0;
    const auto result = std::stoull(value, &consumed);
    if (consumed != value.size()) throw std::invalid_argument("invalid byte count");
    return result;
}

int main(int argc, char** argv) {
    try {
        if (argc == 3 && std::string(argv[1]) == "unlink") dshare::unlink_shared(argv[2]);
        else if (argc == 4 && std::string(argv[1]) == "create") {
            auto buffer = dshare::SharedBuffer::create(argv[2], number(argv[3]));
        } else if (argc == 4 || argc == 5) {
            const std::uint64_t offset = argc == 5 ? number(argv[4]) : 0;
            auto buffer = dshare::SharedBuffer::open(argv[2]);
            if (std::string(argv[1]) == "write") buffer.write(std::string(argv[3]), offset);
            else if (std::string(argv[1]) == "read") {
                const std::uint64_t count = number(argv[3]);
                if (count > std::numeric_limits<std::size_t>::max())
                    throw std::invalid_argument("byte count exceeds size_t");
                const auto capacity = buffer.size();
                if (offset > capacity || count > capacity - offset)
                    throw std::invalid_argument("read range exceeds buffer capacity");
                std::vector<unsigned char> bytes(static_cast<std::size_t>(count));
                buffer.read_into(bytes.data(), bytes.size(), offset);
                for (auto byte : bytes) std::cout << std::hex << std::setfill('0') << std::setw(2) << static_cast<unsigned>(byte);
                std::cout << '\n';
            } else throw std::invalid_argument("unknown operation");
        } else throw std::invalid_argument("invalid arguments");
    } catch (const std::exception& error) {
        std::cerr << "shared buffer: " << error.what() << '\n'
                  << "usage: " << argv[0] << " create NAME SIZE | write NAME TEXT [OFFSET] | read NAME SIZE [OFFSET] | unlink NAME\n";
        return 1;
    }
    return 0;
}
