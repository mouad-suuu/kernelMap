#include <stdlib.h>
#include "fs.h"

struct inode *alloc_inode(void)
{
    struct inode *inode = calloc(1, sizeof(*inode));
    if (inode)
        inode->i_ino = 1;
    return inode;
}

void destroy_inode(struct inode *inode)
{
    free(inode);
}

struct file *open_file(const struct dentry *dentry)
{
    struct file *f = calloc(1, sizeof(*f));
    if (!f)
        return NULL;
    if (dentry)
        f->f_inode = dentry->d_inode;
    return f;
}
