// SPDX-License-Identifier: MIT
#include "dshare.hpp"
#include <iostream>
int main(int argc, char** argv) {
    try {
        auto channel = dshare::Channel::listen(argc > 1 ? argv[1] : "tcp://127.0.0.1:7001");
        const auto bytes = channel.recv();
        std::cout.write(reinterpret_cast<const char*>(bytes.data()), static_cast<std::streamsize>(bytes.size()));
        std::cout << '\n';
        return 0;
    } catch (const std::exception& error) { std::cerr << error.what() << '\n'; return 1; }
}
