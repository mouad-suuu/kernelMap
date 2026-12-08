#include <stdlib.h>
#include <string.h>
#include "mm.h"

/* Allocate and zero-initialize an mm_struct */
struct mm_struct *mm_alloc(void)
{
    struct mm_struct *mm = calloc(1, sizeof(*mm));
    if (mm)
        mm_init(mm, 0);
    return mm;
}

/* Initialize mm_struct fields */
int mm_init(struct mm_struct *mm, unsigned long total_vm)
{
    memset(mm, 0, sizeof(*mm));
    mm->mm_users.counter = 1;
    mm->total_vm = total_vm;
    return 0;
}

/* Inspect total_vm without modifying mm_struct */
unsigned long inspect_mm(const struct mm_struct *mm)
{
    return mm ? mm->total_vm : 0;
}

/* Free mm_struct */
void mmput(struct mm_struct *mm)
{
    if (!mm)
        return;
    if (--mm->mm_users.counter == 0)
        free(mm);
}

/* Allocate a VMA attached to mm */
int create_vma(struct mm_struct *mm, struct vm_area_struct **out_vma)
{
    struct vm_area_struct *vma = calloc(1, sizeof(*vma));
    if (!vma)
        return -1;
    vma->vm_mm = mm;
    *out_vma = vma;
    return 0;
}
