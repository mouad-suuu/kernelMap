#ifndef MINI_MM_H
#define MINI_MM_H

#include "list.h"
#include "fs.h"

struct vm_area_struct;

/**
 * struct mm_struct - virtual address space descriptor.
 */
struct mm_struct {
    struct vm_area_struct *mmap;
    atomic_t mm_users;
    spinlock_t page_table_lock;
    struct list_head mmlist;
    unsigned long total_vm;
    union {
        struct {
            unsigned long start_code;
            unsigned long end_code;
        };
        struct file *exe_file;
    };
};

/**
 * struct vm_area_struct - contiguous virtual memory region.
 */
struct vm_area_struct {
    unsigned long vm_start;
    unsigned long vm_end;
    struct mm_struct *vm_mm;
    struct file *vm_file;
    struct vm_area_struct *vm_next;
};

/* Allocate and initialize a new mm_struct */
struct mm_struct *mm_alloc(void);

/* Initialize an existing mm_struct in place */
int mm_init(struct mm_struct *mm, unsigned long total_vm);

/* Read-only inspection of mm_struct */
unsigned long inspect_mm(const struct mm_struct *mm);

/* Decrement reference count and free mm_struct when zero */
void mmput(struct mm_struct *mm);

/* Create VMA via out-parameter */
int create_vma(struct mm_struct *mm, struct vm_area_struct **out_vma);

/* Duplicate an mm_struct from an uncompiled translation unit */
struct mm_struct *mm_dup_external(const struct mm_struct *oldmm);

/* Increment mm_users counter */
static inline void mmget(struct mm_struct *mm)
{
    mm->mm_users.counter++;
}

#endif
