#ifndef MINI_FS_H
#define MINI_FS_H

#include "list.h"

struct inode;
struct dentry;

/**
 * struct file - represents an open file description.
 */
struct file {
    unsigned int f_flags;
    struct inode *f_inode;
    struct dentry *f_dentry;
    struct list_head f_list;
};

/**
 * struct dentry - directory cache entry linking name to inode.
 */
struct dentry {
    const char *d_name;
    struct inode *d_inode;
    struct dentry *d_parent;
    struct list_head d_subdirs;
    struct list_head d_child;
};

/**
 * struct inode - filesystem object metadata.
 */
struct inode {
    unsigned long i_ino;
    unsigned int i_mode;
    struct list_head i_sb_list;
    struct list_head i_dentry;
};

/* Allocate a fresh inode */
struct inode *alloc_inode(void);

/* Release and free an inode */
void destroy_inode(struct inode *inode);

/* Open a file for a dentry */
struct file *open_file(const struct dentry *dentry);

#endif
