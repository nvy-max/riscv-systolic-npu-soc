#include <stdbool.h>
#include <stdint.h>

#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error NPU input words use little-endian byte lanes
#endif

enum {
    TILE = 4,
    MAX_DIM = 8,
    CASES_PER_SIZE = 8,
    POLL_LIMIT = 65536,
    START_BIT = 1u,
    DONE_BIT = 2u,
};

enum {
    MARKER,
    CASES_4X4,
    SW_4X4_CYCLES,
    HW_4X4_CYCLES,
    CASES_8X8,
    SW_8X8_CYCLES,
    HW_8X8_CYCLES,
    COMPARED_ELEMENTS,
    FAILURE_COORDINATE,
    EXPECTED_VALUE,
    ACTUAL_VALUE,
};

#define BENCH_PASS UINT32_C(0x4e505550)
#define BENCH_FAIL UINT32_C(0x4e505546)
#define NPU_CTRL (*(volatile uint32_t *)0x70000000u)
#define NPU_STATUS (*(const volatile uint32_t *)0x70000004u)
#define NPU_A ((volatile uint32_t *)0x70001000u)
#define NPU_B ((volatile uint32_t *)0x70002000u)
#define NPU_C ((const volatile int32_t *)0x70003000u)
#define MAILBOX ((volatile uint32_t *)0x10000000u)

typedef int8_t input_matrix[MAX_DIM][MAX_DIM];
typedef int32_t result_matrix[MAX_DIM][MAX_DIM];

static _Alignas(4) input_matrix lhs;
static _Alignas(4) input_matrix rhs;
static result_matrix sw_result;
static result_matrix hw_result;
static uint32_t rng_state;

static inline uint32_t read_cycle(void)
{
    uint32_t count;
    __asm__ volatile ("csrr %0, 0xc00" : "=r"(count) : : "memory");
    return count;
}

static int8_t next_i8(void)
{
    rng_state ^= rng_state << 13;
    rng_state ^= rng_state >> 17;
    rng_state ^= rng_state << 5;
    return (int8_t)((int32_t)(rng_state & 255u) - 128);
}

static void fill_inputs(unsigned dim)
{
    for (unsigned row = 0; row < dim; ++row) {
        for (unsigned col = 0; col < dim; ++col) {
            lhs[row][col] = next_i8();
            rhs[row][col] = next_i8();
        }
    }
    lhs[0][0] = INT8_MIN;
    lhs[0][1] = 0;
    lhs[0][2] = INT8_MAX;
    rhs[0][0] = INT8_MAX;
    rhs[1][0] = INT8_MIN;
    rhs[2][0] = 0;
}

/* Tile all three axes. Keep each scalar output in a register across K tiles. */
static __attribute__((noinline)) void software_matmul(
    const input_matrix a, const input_matrix b, result_matrix out, unsigned dim)
{
    for (unsigned row_tile = 0; row_tile < dim; row_tile += TILE) {
        for (unsigned col_tile = 0; col_tile < dim; col_tile += TILE) {
            for (unsigned row = row_tile; row < row_tile + TILE; ++row) {
                for (unsigned col = col_tile; col < col_tile + TILE; ++col) {
                    int32_t sum = 0;
                    for (unsigned k = 0; k < dim; k += TILE) {
                        sum += a[row][k] * b[k][col]
                             + a[row][k + 1] * b[k + 1][col]
                             + a[row][k + 2] * b[k + 2][col]
                             + a[row][k + 3] * b[k + 3][col];
                    }
                    out[row][col] = sum;
                }
            }
        }
    }
}

/* Tile bases and row strides are multiples of four bytes. */
static uint32_t pack_int8x4(const int8_t *bytes)
{
    uint32_t word;
    __builtin_memcpy(&word, __builtin_assume_aligned(bytes, 4), sizeof(word));
    return word;
}

static __attribute__((noinline)) bool hardware_matmul(
    const input_matrix a, const input_matrix b, result_matrix out, unsigned dim)
{
    for (unsigned row_tile = 0; row_tile < dim; row_tile += TILE) {
        for (unsigned col_tile = 0; col_tile < dim; col_tile += TILE) {
            for (unsigned k = 0; k < dim; k += TILE) {
                for (unsigned row = 0; row < TILE; ++row) {
                    NPU_A[row] = pack_int8x4(&a[row_tile + row][k]);
                    NPU_B[row] = pack_int8x4(&b[k + row][col_tile]);
                }
                NPU_CTRL = START_BIT;

                unsigned polls_left = POLL_LIMIT;
                while ((NPU_STATUS & DONE_BIT) == 0) {
                    if (--polls_left == 0) {
                        return false;
                    }
                }

                for (unsigned row = 0; row < TILE; ++row) {
                    for (unsigned col = 0; col < TILE; ++col) {
                        const int32_t tile_value = NPU_C[row * TILE + col];
                        int32_t *output = &out[row_tile + row][col_tile + col];
                        *output = k == 0 ? tile_value : *output + tile_value;
                    }
                }
            }
        }
    }
    return true;
}

static void publish_failure(unsigned dim, unsigned case_id, unsigned row, unsigned col,
                            int32_t expected, int32_t actual)
{
    MAILBOX[FAILURE_COORDINATE] = (dim << 24) | (case_id << 16) | (row << 8) | col;
    MAILBOX[EXPECTED_VALUE] = (uint32_t)expected;
    MAILBOX[ACTUAL_VALUE] = (uint32_t)actual;
    MAILBOX[MARKER] = BENCH_FAIL;
}

static bool bench(unsigned dim, unsigned first_slot)
{
    uint32_t software_cycles = 0;
    uint32_t hardware_cycles = 0;

    for (unsigned case_id = 0; case_id < CASES_PER_SIZE; ++case_id) {
        fill_inputs(dim);

        const uint32_t sw_start = read_cycle();
        software_matmul(lhs, rhs, sw_result, dim);
        software_cycles += read_cycle() - sw_start;

        const uint32_t hw_start = read_cycle();
        const bool completed = hardware_matmul(lhs, rhs, hw_result, dim);
        hardware_cycles += read_cycle() - hw_start;
        if (!completed) {
            publish_failure(dim, case_id, 0xff, 0xff, 0, 0);
            return false;
        }

        for (unsigned row = 0; row < dim; ++row) {
            for (unsigned col = 0; col < dim; ++col) {
                if (sw_result[row][col] != hw_result[row][col]) {
                    publish_failure(dim, case_id, row, col, sw_result[row][col], hw_result[row][col]);
                    return false;
                }
            }
        }
    }

    MAILBOX[first_slot] = CASES_PER_SIZE;
    MAILBOX[first_slot + 1] = software_cycles;
    MAILBOX[first_slot + 2] = hardware_cycles;
    MAILBOX[COMPARED_ELEMENTS] += CASES_PER_SIZE * dim * dim;
    return true;
}

int main(void)
{
    MAILBOX[MARKER] = 0;
    MAILBOX[COMPARED_ELEMENTS] = 0;
    rng_state = UINT32_C(0x400f1c2d);

    if (bench(TILE, CASES_4X4) && bench(MAX_DIM, CASES_8X8)) {
        MAILBOX[MARKER] = BENCH_PASS;
    }
    return 0;
}
