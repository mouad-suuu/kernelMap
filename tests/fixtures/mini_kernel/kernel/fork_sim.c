#include <stdlib.h>
#include "mm.h"

/**
 * mm_dup_external - clone a memory descriptor across fork.
 * @oldmm: source memory descriptor.
 */
struct mm_struct *mm_dup_external(const struct mm_struct *oldmm)
{
    struct mm_struct *copy = calloc(1, sizeof(*copy));
    if (!copy || !oldmm)
        return copy;
    copy->total_vm = oldmm->total_vm;
    copy->mm_users.counter = 1;
    return copy;
}

/* Adjust program break for the current mm_struct */
SYSCALL_DEFINE1(brk, unsigned long, brk)
{
    struct mm_struct *mm = mm_alloc();
    return mm ? 0 : -1;
}
