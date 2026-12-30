/*
 * Android 5.1 (API 22) x86_64 兼容 shim 库 (libapi22compat.so)
 *
 * 为按 API 23/24 编译的 Flutter 官方 x86_64 libflutter.so 以及 Rust 引擎
 * libkugou_engine.so 补齐在 Android 5.1 bionic libc 中尚未导出的符号。
 * 编译参数要求：-O2 -D_FORTIFY_SOURCE=0 -fno-builtin（避免自身调用再次触发 _chk）。
 */
#define _GNU_SOURCE 1
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <net/if.h>
#include <netinet/in.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <unistd.h>

#define EXPORT __attribute__((visibility("default")))

/* 允许 debuggerd 在调试兼容版本时输出完整 native 崩溃栈（MIUI 默认关闭 dumpable） */
__attribute__((constructor)) static void api22compat_ctor(void) {
    prctl(PR_SET_DUMPABLE, 1, 0, 0, 0);
}

struct ifaddrs {
    struct ifaddrs *ifa_next;
    char *ifa_name;
    unsigned int ifa_flags;
    struct sockaddr *ifa_addr;
    struct sockaddr *ifa_netmask;
    union {
        struct sockaddr *ifu_broadaddr;
        struct sockaddr *ifu_dstaddr;
    } ifa_ifu;
    void *ifa_data;
};

EXPORT size_t __fwrite_chk(const void *buf, size_t size, size_t count, FILE *stream, size_t bos) {
    if (bos != (size_t)-1 && size != 0 && count > bos / size) abort();
    return fwrite(buf, size, count, stream);
}

EXPORT ssize_t __write_chk(int fd, const void *buf, size_t count, size_t bos) {
    if (bos != (size_t)-1 && count > bos) abort();
    return write(fd, buf, count);
}

EXPORT ssize_t __pread_chk(int fd, void *buf, size_t count, off_t offset, size_t bos) {
    if (bos != (size_t)-1 && count > bos) abort();
    return pread(fd, buf, count, offset);
}

EXPORT ssize_t __readlink_chk(const char *path, char *buf, size_t size, size_t bos) {
    if (bos != (size_t)-1 && size > bos) abort();
    return readlink(path, buf, size);
}

EXPORT int __poll_chk(struct pollfd *fds, nfds_t n, int timeout, size_t bos) {
    (void)bos;
    return poll(fds, n, timeout);
}

EXPORT char *__gnu_strerror_r(int err, char *buf, size_t n) {
    if (n == 0 || buf == NULL) return buf;
    if (strerror_r(err, buf, n) != 0) {
        snprintf(buf, n, "Unknown error %d", err);
        buf[n - 1] = '\0';
    }
    return buf;
}

EXPORT int posix_madvise(void *addr, size_t len, int advice) {
    long r = syscall(SYS_madvise, addr, len, advice);
    if (r == 0) return 0;
    return errno;
}

EXPORT int __register_atfork(void (*prepare)(void), void (*parent)(void), void (*child)(void), void *dso) {
    (void)dso;
    return pthread_atfork(prepare, parent, child);
}

#ifdef SYS_getrandom
EXPORT ssize_t getrandom(void *buf, size_t buflen, unsigned int flags) {
    long r = syscall(SYS_getrandom, buf, buflen, flags);
    if (r >= 0) return (ssize_t)r;
    /* 内核过老不支持 getrandom 系统调用时退回 /dev/urandom */
    int fd = open("/dev/urandom", O_RDONLY);
    if (fd < 0) return -1;
    size_t off = 0;
    while (off < buflen) {
        ssize_t n = read(fd, (char *)buf + off, buflen - off);
        if (n <= 0) {
            close(fd);
            return -1;
        }
        off += (size_t)n;
    }
    close(fd);
    return (ssize_t)buflen;
}
#endif

static struct sockaddr *dup_sa(const struct sockaddr *sa) {
    if (!sa) return NULL;
    size_t len = (sa->sa_family == AF_INET6) ? sizeof(struct sockaddr_in6) : sizeof(struct sockaddr);
    struct sockaddr *copy = (struct sockaddr *)malloc(len);
    if (copy) memcpy(copy, sa, len);
    return copy;
}

static void append_ifa(struct ifaddrs **head, struct ifaddrs **tail, struct ifaddrs *node) {
    node->ifa_next = NULL;
    if (*tail) (*tail)->ifa_next = node;
    else *head = node;
    *tail = node;
}

static void add_inet6_from_proc(struct ifaddrs **head, struct ifaddrs **tail) {
    FILE *f = fopen("/proc/net/if_inet6", "r");
    if (!f) return;
    char line[256], hexaddr[33], name[IFNAMSIZ];
    unsigned int idx, plen, scope, flags;
    while (fgets(line, sizeof(line), f)) {
        if (sscanf(line, "%32s %x %x %x %x %15s", hexaddr, &idx, &plen, &scope, &flags, name) != 6)
            continue;
        hexaddr[32] = '\0';
        struct ifaddrs *ifa = (struct ifaddrs *)calloc(1, sizeof(struct ifaddrs));
        if (!ifa) break;
        ifa->ifa_name = strdup(name);
        struct sockaddr_in6 *sa = (struct sockaddr_in6 *)calloc(1, sizeof(struct sockaddr_in6));
        struct sockaddr_in6 *nm = (struct sockaddr_in6 *)calloc(1, sizeof(struct sockaddr_in6));
        if (!ifa->ifa_name || !sa || !nm) {
            free(ifa->ifa_name); free(sa); free(nm); free(ifa);
            continue;
        }
        sa->sin6_family = AF_INET6;
        nm->sin6_family = AF_INET6;
        sa->sin6_scope_id = idx;
        nm->sin6_scope_id = idx;
        unsigned char *ap = (unsigned char *)&sa->sin6_addr;
        for (int i = 0; i < 16; i++) {
            unsigned int byte = 0;
            sscanf(hexaddr + i * 2, "%2x", &byte);
            ap[i] = (unsigned char)byte;
        }
        unsigned char *mp = (unsigned char *)&nm->sin6_addr;
        for (int i = 0; i < (int)(plen / 8); i++) mp[i] = 0xff;
        if ((plen % 8) != 0 && (plen / 8) < 16) {
            mp[plen / 8] = (unsigned char)(0xff << (8 - (plen % 8)));
        }
        ifa->ifa_addr = (struct sockaddr *)sa;
        ifa->ifa_netmask = (struct sockaddr *)nm;
        /* 查询 IPv4 接口时顺手取 flags（如没有则默认 UP） */
        ifa->ifa_flags = IFF_UP | IFF_RUNNING;
        int s = socket(AF_INET, SOCK_DGRAM, 0);
        if (s >= 0) {
            struct ifreq req;
            memset(&req, 0, sizeof(req));
            strncpy(req.ifr_name, name, IFNAMSIZ - 1);
            if (ioctl(s, SIOCGIFFLAGS, &req) == 0) ifa->ifa_flags = (unsigned int)req.ifr_flags;
            close(s);
        }
        append_ifa(head, tail, ifa);
    }
    fclose(f);
}

EXPORT int getifaddrs(struct ifaddrs **out) {
    if (!out) return -1;
    *out = NULL;
    int s = socket(AF_INET, SOCK_DGRAM, 0);
    if (s < 0) return -1;

    size_t bufsz = 8192;
    struct ifreq *buf = (struct ifreq *)calloc(1, bufsz);
    if (!buf) { close(s); return -1; }

    struct ifconf ifc;
    memset(&ifc, 0, sizeof(ifc));
    ifc.ifc_len = (int)bufsz;
    ifc.ifc_buf = (char *)buf;
    while (ioctl(s, SIOCGIFCONF, &ifc) == 0) {
        if (ifc.ifc_len < (int)bufsz - (int)sizeof(struct ifreq)) break;
        bufsz *= 2;
        if (bufsz > 262144) break;
        free(buf);
        buf = (struct ifreq *)calloc(1, bufsz);
        if (!buf) { close(s); return -1; }
        memset(&ifc, 0, sizeof(ifc));
        ifc.ifc_len = (int)bufsz;
        ifc.ifc_buf = (char *)buf;
    }

    struct ifaddrs *head = NULL, *tail = NULL;
    size_t stride = sizeof(struct ifreq);
    int n = (int)(ifc.ifc_len / stride);
    for (int i = 0; i < n; i++) {
        struct ifreq *r = (struct ifreq *)((char *)buf + i * stride);
        struct ifaddrs *ifa = (struct ifaddrs *)calloc(1, sizeof(struct ifaddrs));
        if (!ifa) continue;
        ifa->ifa_name = strdup(r->ifr_name);
        if (!ifa->ifa_name) { free(ifa); continue; }

        struct ifreq q;
        memset(&q, 0, sizeof(q));
        strncpy(q.ifr_name, r->ifr_name, IFNAMSIZ - 1);
        if (ioctl(s, SIOCGIFFLAGS, &q) == 0) ifa->ifa_flags = (unsigned int)q.ifr_flags;

        memset(&q, 0, sizeof(q));
        strncpy(q.ifr_name, r->ifr_name, IFNAMSIZ - 1);
        if (ioctl(s, SIOCGIFADDR, &q) == 0)
            ifa->ifa_addr = dup_sa(&q.ifr_addr);

        memset(&q, 0, sizeof(q));
        strncpy(q.ifr_name, r->ifr_name, IFNAMSIZ - 1);
        if (ioctl(s, SIOCGIFNETMASK, &q) == 0)
            ifa->ifa_netmask = dup_sa(&q.ifr_addr);

        if (ifa->ifa_flags & IFF_POINTOPOINT) {
            memset(&q, 0, sizeof(q));
            strncpy(q.ifr_name, r->ifr_name, IFNAMSIZ - 1);
            if (ioctl(s, SIOCGIFDSTADDR, &q) == 0)
                ifa->ifa_ifu.ifu_dstaddr = dup_sa(&q.ifr_addr);
        } else if (ifa->ifa_flags & IFF_BROADCAST) {
            memset(&q, 0, sizeof(q));
            strncpy(q.ifr_name, r->ifr_name, IFNAMSIZ - 1);
            if (ioctl(s, SIOCGIFBRDADDR, &q) == 0)
                ifa->ifa_ifu.ifu_broadaddr = dup_sa(&q.ifr_addr);
        }
        append_ifa(&head, &tail, ifa);
    }
    free(buf);
    close(s);

    add_inet6_from_proc(&head, &tail);
    if (!head) return -1;
    *out = head;
    return 0;
}

EXPORT void freeifaddrs(struct ifaddrs *ifa) {
    while (ifa) {
        struct ifaddrs *next = ifa->ifa_next;
        free(ifa->ifa_name);
        free(ifa->ifa_addr);
        free(ifa->ifa_netmask);
        free(ifa->ifa_ifu.ifu_broadaddr);
        free(ifa);
        ifa = next;
    }
}
