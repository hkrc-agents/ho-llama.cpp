// Independent scalar check using exactly representable block scales, offsets and products.
#include <cstring>
static int test_harmony_q5_matmul(bool verbose) {
    for (ggml_type type : {GGML_TYPE_Q5_0, GGML_TYPE_Q5_1, GGML_TYPE_Q5_K}) {
        const bool affine = type == GGML_TYPE_Q5_1, kquant = type == GGML_TYPE_Q5_K;
        const ggml_type xt = kquant ? GGML_TYPE_Q8_K : affine ? GGML_TYPE_Q8_1 : GGML_TYPE_Q8_0;
        int checked = 0;
        for (int blocks : {1, 3, 7})
            for (int rows : {64, 65})
                for (int tokens : {1, 4, 8, 16, 17, 32}) {
                    int unit = kquant ? 256 : 32, k = unit * blocks;
                    auto ctx = ggml_init({4 * 1024 * 1024, nullptr, false});
                    if (!ctx)
                        return 1;
                    auto w = ggml_new_tensor_2d(ctx, type, k, rows);
                    auto x = ggml_new_tensor_2d(ctx, xt, k, tokens);
                    std::vector<float> weights(rows * k), activations(tokens * k);
                    uint32_t rng = 71;
                    auto random_byte = [&]() {
                        rng = rng * 1664525u + 1013904223u;
                        return rng >> 24;
                    };
                    auto half = [](uint8_t *b, float d) {
                        auto h = ggml_fp32_to_fp16(d);
                        memcpy(b, &h, 2);
                    };
                    for (int r = 0; r < rows; ++r) {
                        for (int g = 0; g < blocks; ++g) {
                            uint8_t *b = (uint8_t *)w->data + r * w->nb[1] + ggml_type_size(type) * g;
                            for (size_t i = 0; i < ggml_type_size(type); ++i)
                                b[i] = random_byte();
                            half(b, (r + g) % 2 ? -0.125f : 0.25f);
                            if (affine || kquant)
                                half(b + 2, (r + g) % 2 ? -0.25f : 0.125f);
                            if (kquant)
                                memset(b + 4, 1, 12); // bounded scale/min, exact FP32 products
                        }
                        ggml_get_type_traits(type)->to_float((char *)w->data + r * w->nb[1], weights.data() + r * k, k);
                    }
                    for (int r = 0; r < tokens; ++r)
                        for (int g = 0; g < blocks; ++g) {
                            uint8_t *b = (uint8_t *)x->data + r * x->nb[1] + ggml_type_size(xt) * g;
                            float scale = (r + g) % 2 ? 0.25f : 0.125f;
                            if (kquant)
                                memcpy(b, &scale, 4);
                            else
                                half(b, scale);
                            int8_t *v = (int8_t *)(b + (xt == GGML_TYPE_Q8_0 ? 2 : 4));
                            int total = 0;
                            for (int j = 0; j < unit; ++j) {
                                v[j] = int(random_byte() % 31) - 15;
                                total += v[j];
                                activations[r * k + g * unit + j] = scale * v[j];
                                if (kquant && j % 16 == 15) {
                                    int16_t sum = total;
                                    memcpy(b + 260 + 2 * (j / 16), &sum, 2);
                                    total = 0;
                                }
                            }
                            if (affine)
                                half(b + 2, total * scale);
                        }
                    auto y = ggml_mul_mat(ctx, w, x);
                    auto graph = ggml_new_graph(ctx);
                    ggml_build_forward_expand(graph, y);
                    auto plan = ggml_graph_plan(graph, 1, nullptr);
                    std::vector<uint8_t> work(plan.work_size);
                    plan.work_data = work.data();
                    if (ggml_graph_compute(graph, &plan) != GGML_STATUS_SUCCESS) {
                        ggml_free(ctx);
                        return 1;
                    }
                    for (int j = 0; j < tokens; ++j)
                        for (int i = 0; i < rows; ++i) {
                            double expected = 0;
                            for (int t = 0; t < k; ++t)
                                expected += double(weights[i * k + t]) * activations[j * k + t];
                            if (((float *)y->data)[j * rows + i] != expected) {
                                fprintf(stderr, "%s K=%d rows=%d tokens=%d at (%d,%d): expected %g, got %g\n",
                                        ggml_type_name(type), k, rows, tokens, i, j, expected,
                                        ((float *)y->data)[j * rows + i]);
                                ggml_free(ctx);
                                return 1;
                            }
                            ++checked;
                        }
                    ggml_free(ctx);
                }
        if (verbose)
            fprintf(stdout, "{\"format\":\"%s\",\"shapes\":36,\"exact_outputs\":%d}\n", ggml_type_name(type), checked);
    }
    return 0;
}
