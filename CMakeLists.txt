cmake_minimum_required(VERSION 3.20)
project(dshare VERSION 0.1.0 LANGUAGES C)

option(DSHARE_BUILD_EXAMPLES "Build C and C++ send/receive examples" ON)
option(DSHARE_BUILD_TESTS "Enable Python integration tests" ON)

add_library(dshare SHARED src/dshare.c src/dshare_shared.c)
add_library(dshare::dshare ALIAS dshare)
target_compile_features(dshare PRIVATE c_std_99)
set_target_properties(dshare PROPERTIES C_EXTENSIONS OFF VERSION ${PROJECT_VERSION} SOVERSION 0)
target_include_directories(dshare PUBLIC $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include> $<INSTALL_INTERFACE:include>)
if(CMAKE_C_COMPILER_ID MATCHES "Clang|GNU")
  target_compile_options(dshare PRIVATE -Wall -Wextra -Wpedantic)
endif()
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
  target_link_libraries(dshare PRIVATE rt)
endif()
if(NOT UNIX)
  message(FATAL_ERROR "dshare currently supports POSIX macOS/Linux only")
endif()

if(DSHARE_BUILD_EXAMPLES)
  add_executable(dshare_send examples/c/send.c)
  target_link_libraries(dshare_send PRIVATE dshare)
  add_executable(dshare_receive examples/c/receive.c)
  target_link_libraries(dshare_receive PRIVATE dshare)
  add_executable(dshare_shared examples/c/shared_buffer.c)
  target_link_libraries(dshare_shared PRIVATE dshare)
endif()

if(DSHARE_BUILD_TESTS)
  enable_testing()
  find_package(Python3 COMPONENTS Interpreter REQUIRED)
  add_test(NAME dshare_core COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/tests/test_core.py --library $<TARGET_FILE:dshare>)
  set_tests_properties(dshare_core PROPERTIES TIMEOUT 30)
endif()

include(GNUInstallDirs)
install(TARGETS dshare EXPORT dshareTargets LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR} ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR} RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
install(FILES include/dshare.h include/dshare_shared.h DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})

# Thin C++11 owners use the same C ABI and shared library.
if(DSHARE_BUILD_EXAMPLES)
  enable_language(CXX)
  add_executable(dshare_cpp_send examples/cpp/send.cpp)
  target_compile_features(dshare_cpp_send PRIVATE cxx_std_11)
  target_link_libraries(dshare_cpp_send PRIVATE dshare)
  add_executable(dshare_cpp_receive examples/cpp/receive.cpp)
  target_compile_features(dshare_cpp_receive PRIVATE cxx_std_11)
  target_link_libraries(dshare_cpp_receive PRIVATE dshare)
  add_executable(dshare_cpp_shared examples/cpp/shared_buffer.cpp)
  target_compile_features(dshare_cpp_shared PRIVATE cxx_std_11)
  target_link_libraries(dshare_cpp_shared PRIVATE dshare)
endif()
install(FILES include/dshare.hpp include/dshare_shared.hpp DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})

include(CMakePackageConfigHelpers)
configure_package_config_file(cmake/dshareConfig.cmake.in
  ${CMAKE_CURRENT_BINARY_DIR}/dshareConfig.cmake
  INSTALL_DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/dshare)
write_basic_package_version_file(${CMAKE_CURRENT_BINARY_DIR}/dshareConfigVersion.cmake
  VERSION ${PROJECT_VERSION} COMPATIBILITY SameMinorVersion)
install(EXPORT dshareTargets NAMESPACE dshare:: DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/dshare)
install(FILES ${CMAKE_CURRENT_BINARY_DIR}/dshareConfig.cmake
              ${CMAKE_CURRENT_BINARY_DIR}/dshareConfigVersion.cmake
  DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/dshare)
install(FILES LICENSE DESTINATION ${CMAKE_INSTALL_DATADIR}/licenses/dshare)
