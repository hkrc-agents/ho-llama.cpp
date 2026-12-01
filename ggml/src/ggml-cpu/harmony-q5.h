#pragma once

// Included only by the HarmonyOS AArch64 I8MM translation unit.
#include <arm_neon.h>

// Two rows, four successive groups of eight signed lanes in SMMLA order.
typedef struct {
    int8x16_t v[4];
} q5_pair;
static inline void q5_unpack(const uint8_t *qh, const uint8_t *qs, bool affine, int8x16_t *lo, int8x16_t *hi) {
    uint32_t bits;
    memcpy(&bits, qh, sizeof(bits));
    uint8x16_t high = vreinterpretq_u8_u32(vdupq_n_u32(bits));
    const uint8x16_t mask = {1, 2, 4, 8, 16, 32, 64, 128, 1, 2, 4, 8, 16, 32, 64, 128};
    const uint8x16_t idx = {0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1};
    uint8x16_t packed = vld1q_u8(qs);
    uint8x16_t sublo = vbicq_u8(vdupq_n_u8(16), vtstq_u8(vqtbl1q_u8(high, idx), mask));
    uint8x16_t subhi = vbicq_u8(vdupq_n_u8(16), vtstq_u8(vqtbl1q_u8(high, vaddq_u8(idx, vdupq_n_u8(2))), mask));
    *lo = vreinterpretq_s8_u8(vsubq_u8(vandq_u8(packed, vdupq_n_u8(15)), sublo));
    *hi = vreinterpretq_s8_u8(vsubq_u8(vshrq_n_u8(packed, 4), subhi));
    // Q5_0 uses [-16,15]; Q5_1 uses [0,31] with a separate group offset.
    if (affine) {
        *lo = vaddq_s8(*lo, vdupq_n_s8(16));
        *hi = vaddq_s8(*hi, vdupq_n_s8(16));
    }
}

static inline q5_pair q5_pair_rows(int8x16_t l0, int8x16_t h0, int8x16_t l1, int8x16_t h1) {
    return (q5_pair){{vcombine_s8(vget_low_s8(l0), vget_low_s8(l1)), vcombine_s8(vget_high_s8(l0), vget_high_s8(l1)),
                      vcombine_s8(vget_low_s8(h0), vget_low_s8(h1)), vcombine_s8(vget_high_s8(h0), vget_high_s8(h1))}};
}

static inline float q5_scale(ggml_fp16_t bits) {
    __fp16 value;
    memcpy(&value, &bits, sizeof(value));
    return (float)value;
}

static inline __attribute__((always_inline)) void q5_gemm_4x8(const char *weights, size_t ws, const char *acts,
                                                              size_t as, char *dest, size_t ds, int64_t blocks,
                                                              bool affine) {
    float32x4_t sum[4][2] = {0};
    for (int64_t k = 0; k < blocks; ++k) {
        q5_pair w[2];
        float32x4_t wd[2], minimum[2];
        for (int i = 0; i < 2; ++i) {
            int8x16_t l0, h0, l1, h1;
            float32x2_t pair;
            if (affine) {
                const block_q5_1 *a = (const block_q5_1 *)(weights + 2 * i * ws) + k;
                const block_q5_1 *b = (const block_q5_1 *)(weights + (2 * i + 1) * ws) + k;
                q5_unpack(a->qh, a->qs, true, &l0, &h0);
                q5_unpack(b->qh, b->qs, true, &l1, &h1);
                pair = (float32x2_t){q5_scale(a->d), q5_scale(b->d)};
                float32x2_t offsets = {q5_scale(a->m), q5_scale(b->m)};
                minimum[i] = vcombine_f32(offsets, offsets);
            } else {
                const block_q5_0 *a = (const block_q5_0 *)(weights + 2 * i * ws) + k;
                const block_q5_0 *b = (const block_q5_0 *)(weights + (2 * i + 1) * ws) + k;
                q5_unpack(a->qh, a->qs, false, &l0, &h0);
                q5_unpack(b->qh, b->qs, false, &l1, &h1);
                pair = (float32x2_t){q5_scale(a->d), q5_scale(b->d)};
            }
            w[i] = q5_pair_rows(l0, h0, l1, h1);
            wd[i] = vcombine_f32(pair, pair);
        }
        for (int j = 0; j < 4; ++j) {
            const int8_t *q0, *q1;
            float scale0, scale1;
            float32x4_t activation_sum;
            if (affine) {
                const block_q8_1 *a = (const block_q8_1 *)(acts + 2 * j * as) + k;
                const block_q8_1 *b = (const block_q8_1 *)(acts + (2 * j + 1) * as) + k;
                q0 = a->qs;
                q1 = b->qs;
                scale0 = q5_scale(a->d);
                scale1 = q5_scale(b->d);
                activation_sum = vcombine_f32(vdup_n_f32(q5_scale(a->s)), vdup_n_f32(q5_scale(b->s)));
            } else {
                const block_q8_0 *a = (const block_q8_0 *)(acts + 2 * j * as) + k;
                const block_q8_0 *b = (const block_q8_0 *)(acts + (2 * j + 1) * as) + k;
                q0 = a->qs;
                q1 = b->qs;
                scale0 = q5_scale(a->d);
                scale1 = q5_scale(b->d);
            }
            q5_pair x = q5_pair_rows(vld1q_s8(q0), vld1q_s8(q0 + 16), vld1q_s8(q1), vld1q_s8(q1 + 16));
            float32x4_t xd = vcombine_f32(vdup_n_f32(scale0), vdup_n_f32(scale1));
            for (int i = 0; i < 2; ++i) {
                int32x4_t dot = vdupq_n_s32(0);
                for (int s = 0; s < 4; ++s)
                    dot = vmmlaq_s32(dot, x.v[s], w[i].v[s]);
                sum[j][i] = vfmaq_f32(sum[j][i], vcvtq_f32_s32(dot), vmulq_f32(wd[i], xd));
                if (affine)
                    sum[j][i] = vfmaq_f32(sum[j][i], minimum[i], activation_sum);
            }
        }
    }
    for (int j = 0; j < 4; ++j) {
        vst1q_f32((float *)(dest + 2 * j * ds), vcombine_f32(vget_low_f32(sum[j][0]), vget_low_f32(sum[j][1])));
        vst1q_f32((float *)(dest + (2 * j + 1) * ds), vcombine_f32(vget_high_f32(sum[j][0]), vget_high_f32(sum[j][1])));
    }
}
