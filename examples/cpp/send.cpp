// SPDX-License-Identifier: MIT
#include "dshare.hpp"
#include <iostream>
int main(int argc, char** argv) {
    try {
        auto channel = dshare::Channel::connect(argc > 1 ? argv[1] : "tcp://127.0.0.1:7001");
        channel.send(std::string(argc > 2 ? argv[2] : "hello from C++"));
        return 0;
    } catch (const std::exception& error) { std::cerr << error.what() << '\n'; return 1; }
}
