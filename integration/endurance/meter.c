// Windows / MinGW, system allocator. Count only references redirected by GNU ld.
#include <malloc.h>
#include <stdint.h>
#include <stdlib.h>

extern void *__real_malloc(size_t);
extern void __real_free(void *);
static int64_t balance;

void *__wrap_malloc(size_t n) {
    void *p = __real_malloc(n);
    if (p) balance += (int64_t)_msize(p);
    return p;
}

void __wrap_free(void *p) {
    if (p) balance -= (int64_t)_msize(p);
    __real_free(p);
}

int32_t mp_live(void) {
    return (int32_t)balance;
}
