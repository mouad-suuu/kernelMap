#include "fs.h"

/* Open a file relative to a directory fd */
SYSCALL_DEFINE3(openat, int, dfd, const char *, filename, int, flags)
{
    struct dentry *d = NULL;
    struct file *f = open_file(d);
    return f ? 3 : -1;
}
