#ifndef MINI_LIST_H
#define MINI_LIST_H

/* Intrusive doubly-linked list node */
struct list_head {
    struct list_head *next;
    struct list_head *prev;
};

typedef struct {
    volatile int counter;
} atomic_t;

typedef struct {
    int locked;
} spinlock_t;

#endif
