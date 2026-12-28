# Add only a host-side adapter to the supplied RA CModel build.
add_executable(ako-soc-runner "${CMAKE_CURRENT_LIST_DIR}/runner.cpp")
target_compile_features(ako-soc-runner PRIVATE cxx_std_17)
target_link_libraries(ako-soc-runner PRIVATE ra_kmh_soc)
