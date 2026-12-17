#pragma once
#include "network.h"
#define MAILBOX ((volatile uint32_t *)0x10000000u)
#define POOL ((uint32_t *)0x10001000u)
#define BYTES(off) ((int8_t *)(POOL + (off)))
#define ACC(off) ((int32_t *)(POOL + (off)))
#define FAIL 0x4e505546u
#define PASS 0x4e505550u

void init_engine(void);
void linear1(unsigned rows);
void linear2(unsigned rows);
