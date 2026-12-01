function(ggml_ohos_cpu_variants backend sources flags definitions)
    find_package(Python3 REQUIRED COMPONENTS Interpreter)
    set(src "${CMAKE_CURRENT_SOURCE_DIR}/ggml-cpu/arch/arm/ohos")
    set(out "${CMAKE_CURRENT_BINARY_DIR}/${backend}-ohos")
    set(header "${CMAKE_CURRENT_SOURCE_DIR}/../include/ggml-cpu.h")
    add_custom_command(
        OUTPUT "${out}/backend.c" "${out}/dispatch.c" "${out}/abi.h"
        COMMAND "${Python3_EXECUTABLE}" "${src}/link_variants.py"
            --output "${out}" --cpu-header "${header}" --template "${src}/dispatch.S"
        DEPENDS "${src}/link_variants.py" "${src}/dispatch.S" "${header}"
        VERBATIM)
    add_custom_target(${backend}-ohos-abi DEPENDS "${out}/backend.c" "${out}/dispatch.c" "${out}/abi.h")

    foreach(variant portable tuned)
        set(target "ggml-ohos-${variant}")
        add_library(${target} SHARED ${sources} "${out}/backend.c")
        add_dependencies(${target} ${backend}-ohos-abi)
        target_compile_features(${target} PRIVATE c_std_11 cxx_std_17)
        target_include_directories(${target} PRIVATE .. . ggml-cpu "${out}")
        target_compile_definitions(${target} PRIVATE
            $<TARGET_PROPERTY:${backend},COMPILE_DEFINITIONS> ${definitions})
        target_link_libraries(${target} PRIVATE ggml-base)
        target_link_options(${target} PRIVATE "LINKER:--version-script=${src}/exports.map" "LINKER:--no-undefined")
        set_property(TARGET ${target} APPEND PROPERTY LINK_DEPENDS "${src}/exports.map")
        if (GGML_CPU_KLEIDIAI)
            target_link_libraries(${target} PRIVATE kleidiai)
        endif()
        target_compile_options(${target} PRIVATE ${flags} -fno-lto)
        set_target_properties(${target} PROPERTIES INSTALL_RPATH "$ORIGIN")
        install(TARGETS ${target} LIBRARY)
    endforeach()
    target_compile_options(ggml-ohos-tuned PRIVATE -march=armv8.6-a+dotprod+fp16+i8mm)
    add_dependencies(${backend} ${backend}-ohos-abi ggml-ohos-portable ggml-ohos-tuned)
    target_include_directories(${backend} PRIVATE "${out}")
    target_link_libraries(${backend} PRIVATE ${CMAKE_DL_LIBS})
    target_sources(${backend} PRIVATE "${src}/select.c" "${out}/dispatch.c")
endfunction()
