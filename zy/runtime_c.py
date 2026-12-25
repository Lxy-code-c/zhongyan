# -*- coding: utf-8 -*-
"""中言生成 C 代码时附带的运行时（纯 C99，无需任何第三方库）。

这些函数就是“中言的内置能力”在 C 世界里的实现：
打印、文本按字计数、列表、随机、输入、类型转换、以及带中文提示的错误。
"""

RUNTIME = r"""
/* ==================== 中言运行时（自动生成，不必手改） ==================== */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>
#include <stdarg.h>

#ifdef _WIN32
#include <windows.h>
#endif

typedef long long zy_int;
typedef char* zy_str;

static void zy_panic(const char* msg) {
    fflush(stdout);
    fprintf(stderr, "\n运行出错：%s\n", msg);
    exit(1);
}

/* ---------------- 文本 ---------------- */
static zy_str zy_str_dup(const char* s) {
    size_t n;
    char* p;
    if (!s) s = "";
    n = strlen(s) + 1;
    p = (char*)malloc(n);
    memcpy(p, s, n);
    return p;
}

/* 整数转文本：自己算，不用 printf 的 %lld——老版 Windows 运行时也稳 */
static zy_str zy_i64_str(zy_int v) {
    char b[32];
    int i = 30;
    unsigned long long u;
    b[31] = 0;
    u = (v < 0) ? (unsigned long long)(-(unsigned long long)v) : (unsigned long long)v;
    if (u == 0) b[i--] = '0';
    while (u) { b[i--] = (char)('0' + (int)(u % 10)); u /= 10; }
    if (v < 0) b[i--] = '-';
    return zy_str_dup(b + i + 1);
}

static zy_str zy_fmt_int(zy_int v) {
    return zy_i64_str(v);
}

static zy_str zy_fmt_num(double v) {
    char b[64];
    char* p;
    if (v != v) return zy_str_dup("非数");
    if (v > 1e308) return zy_str_dup("无穷");
    if (v < -1e308) return zy_str_dup("负无穷");
    if (fabs(v - round(v)) < 1e-12 && fabs(v) < 1e16) {
        return zy_i64_str((zy_int)llround(v));
    }
    snprintf(b, sizeof b, "%.10f", v);
    p = b + strlen(b) - 1;
    while (p > b && *p == '0') { *p = 0; p--; }
    if (p > b && *p == '.') *p = 0;
    return zy_str_dup(b);
}

static zy_str zy_fmt_bool(zy_int v) { return zy_str_dup(v ? "真" : "假"); }

static zy_str zy_cat(const char* a, const char* b) {
    size_t la, lb;
    char* p;
    if (!a) a = "";
    if (!b) b = "";
    la = strlen(a);
    lb = strlen(b);
    p = (char*)malloc(la + lb + 1);
    if (!p) zy_panic("内存不够了");
    memcpy(p, a, la);
    memcpy(p + la, b, lb + 1);
    return p;
}

/* ---------------- 按“字”处理 UTF-8 ---------------- */
static zy_int zy_charlen(unsigned char c) {
    if (c < 0x80) return 1;
    if ((c >> 5) == 0x6) return 2;
    if ((c >> 4) == 0xE) return 3;
    if ((c >> 3) == 0x1E) return 4;
    return 1;
}

static zy_int zy_text_len(const char* s) {
    zy_int n = 0;
    const unsigned char* p = (const unsigned char*)s;
    if (!s) return 0;
    for (; *p; p++) if ((*p & 0xC0) != 0x80) n++;
    return n;
}

static const unsigned char* zy_ptr_at(const char* s, zy_int idx) {
    const unsigned char* p = (const unsigned char*)s;
    while (*p && idx > 0) {
        p++;
        while ((*p & 0xC0) == 0x80) p++;
        idx--;
    }
    return p;
}

static zy_str zy_text_at(const char* s, zy_int i) {
    zy_int n = zy_text_len(s);
    zy_int k;
    char buf[8];
    const unsigned char* p;
    if (i < 0) i += n;
    if (i < 0 || i >= n) {
        char msg[160];
        snprintf(msg, sizeof msg, "文本下标 %s 超出范围（一共 %s 个字）",
                 zy_i64_str(i), zy_i64_str(n));
        zy_panic(msg);
    }
    p = zy_ptr_at(s, i);
    k = zy_charlen(*p);
    memcpy(buf, p, (size_t)k);
    buf[k] = 0;
    return zy_str_dup(buf);
}

static zy_str zy_text_slice(const char* s, zy_int a, zy_int b, zy_int has_a, zy_int has_b) {
    zy_int n = zy_text_len(s);
    const unsigned char* p;
    const unsigned char* q;
    size_t len;
    char* out;
    if (!has_a) a = 0;
    if (!has_b) b = n;
    if (a < 0) a += n;
    if (b < 0) b += n;
    if (a < 0) a = 0;
    if (b > n) b = n;
    if (b < a) b = a;
    p = zy_ptr_at(s, a);
    q = zy_ptr_at(s, b);
    len = (size_t)(q - p);
    out = (char*)malloc(len + 1);
    memcpy(out, p, len);
    out[len] = 0;
    return out;
}

static zy_str zy_text_repeat(const char* s, zy_int times) {
    zy_str out;
    zy_int i;
    size_t len;
    if (!s) s = "";
    if (times < 0) times = 0;
    len = strlen(s);
    out = (char*)malloc((size_t)(len * (size_t)times) + 1);
    out[0] = 0;
    for (i = 0; i < times; i++) memcpy(out + len * (size_t)i, s, len);
    out[len * (size_t)times] = 0;
    return out;
}

static zy_int zy_text_find(const char* s, const char* sub) {
    const char* p;
    const unsigned char* q;
    zy_int n = 0;
    if (!s || !sub) return -1;
    p = strstr(s, sub);
    if (!p) return -1;
    for (q = (const unsigned char*)s; (const char*)q < p; q++)
        if ((*q & 0xC0) != 0x80) n++;
    return n;
}

static zy_int zy_text_eq(const char* a, const char* b) {
    if (!a) a = "";
    if (!b) b = "";
    return strcmp(a, b) == 0;
}

static zy_int zy_text_cmp(const char* a, const char* b) {
    int r;
    if (!a) a = "";
    if (!b) b = "";
    r = strcmp(a, b);
    return r < 0 ? -1 : (r > 0 ? 1 : 0);
}

static zy_int zy_text_to_int(const char* s) {
    char* end;
    char* e2;
    char msg[256];
    long long v;
    double d;
    if (!s) return 0;
    v = strtoll(s, &end, 10);
    e2 = end;
    while (*e2 == ' ' || *e2 == '\t' || *e2 == '\r' || *e2 == '\n') e2++;
    if (end != s && *e2 == 0) return (zy_int)v;
    d = strtod(s, &end);
    e2 = end;
    while (*e2 == ' ' || *e2 == '\t' || *e2 == '\r' || *e2 == '\n') e2++;
    if (end != s && *e2 == 0) return (zy_int)d;
    snprintf(msg, sizeof msg, "“%s”不是数字，转不了整数", s);
    zy_panic(msg);
    return 0;
}

static double zy_text_to_num(const char* s) {
    char* end;
    char* e2;
    char msg[256];
    double d;
    if (!s) return 0;
    d = strtod(s, &end);
    e2 = end;
    while (*e2 == ' ' || *e2 == '\t' || *e2 == '\r' || *e2 == '\n') e2++;
    if (end == s || *e2 != 0) {
        snprintf(msg, sizeof msg, "“%s”不是数字，转不了小数", s);
        zy_panic(msg);
    }
    return d;
}

/* ---------------- 算术（带中文提示的检查） ---------------- */
static double zy_div(double a, double b) {
    if (b == 0.0) zy_panic("不能除以 0");
    return a / b;
}

/* 整数加/减/乘走带溢出的版本：C 的 long long 溢出是未定义行为，
   实际会静默回绕，而解释器用的是任意精度整数——不拦就会出现
   “运行按钮给出 9223372036854775808、编译成 exe 却打印负数”的分歧。
   这里统一在溢出时给中文提示，和解释器保持同一句话。

   __builtin_*_overflow 只有 GCC / Clang 认，TinyCC 不认（免安装版自带的就是 tcc），
   所以没有内建时退回纯 C 判断，结果完全一样。 */
#define ZY_I64_MAX 9223372036854775807LL
#define ZY_I64_MIN (-9223372036854775807LL - 1)

static int zy_add_of(zy_int a, zy_int b, zy_int* r) {
#if !defined(__TINYC__) && (defined(__GNUC__) || defined(__clang__))
    return __builtin_add_overflow(a, b, r);
#else
    if ((b > 0 && a > ZY_I64_MAX - b) || (b < 0 && a < ZY_I64_MIN - b)) return 1;
    *r = a + b;
    return 0;
#endif
}

static int zy_sub_of(zy_int a, zy_int b, zy_int* r) {
#if !defined(__TINYC__) && (defined(__GNUC__) || defined(__clang__))
    return __builtin_sub_overflow(a, b, r);
#else
    if ((b > 0 && a < ZY_I64_MIN + b) || (b < 0 && a > ZY_I64_MAX + b)) return 1;
    *r = a - b;
    return 0;
#endif
}

static int zy_mul_of(zy_int a, zy_int b, zy_int* r) {
#if !defined(__TINYC__) && (defined(__GNUC__) || defined(__clang__))
    return __builtin_mul_overflow(a, b, r);
#else
    if (a > 0) {
        if (b > 0) { if (a > ZY_I64_MAX / b) return 1; }
        else if (b < 0) { if (b < ZY_I64_MIN / a) return 1; }
    } else if (a < 0) {
        if (b > 0) { if (a < ZY_I64_MIN / b) return 1; }
        else if (b < 0) { if (a != 0 && b < ZY_I64_MAX / a) return 1; }
    }
    *r = a * b;
    return 0;
#endif
}

static zy_int zy_add_int(zy_int a, zy_int b) {
    zy_int r;
    if (zy_add_of(a, b, &r)) zy_panic("整数超出范围（-9223372036854775808 ~ 9223372036854775807）");
    return r;
}

static zy_int zy_sub_int(zy_int a, zy_int b) {
    zy_int r;
    if (zy_sub_of(a, b, &r)) zy_panic("整数超出范围（-9223372036854775808 ~ 9223372036854775807）");
    return r;
}

static zy_int zy_mul_int(zy_int a, zy_int b) {
    zy_int r;
    if (zy_mul_of(a, b, &r)) zy_panic("整数超出范围（-9223372036854775808 ~ 9223372036854775807）");
    return r;
}

static zy_int zy_mod_int(zy_int a, zy_int b) {
    zy_int r;
    if (b == 0) zy_panic("不能对 0 取余");
    /* 和解释器保持一致：余数符号跟着“除数”走（数学上的余数），
       而不是 C 的“跟着被除数走”。-7 % 3 得 2，不是 -1。 */
    r = a % b;
    if (r != 0 && ((r < 0) != (b < 0))) r += b;
    return r;
}

static zy_int zy_ipow(zy_int base, zy_int exp) {
    zy_int r = 1;
    zy_int i;
    if (exp < 0) return 0;
    for (i = 0; i < exp; i++) r *= base;
    return r;
}

static double zy_sqrt(double v) {
    if (v < 0) zy_panic("负数不能开平方");
    return sqrt(v);
}

/* ---------------- 列表 ----------------
   kind: 1=整数 2=小数 3=文本
   变量里存的是 zy_list*，所以两个变量指向同一个列表时跟解释器行为一致
*/
typedef struct zy_list {
    void* data;
    zy_int len;
    zy_int cap;
    zy_int esize;
    zy_int kind;
} zy_list;

static zy_list* zy_list_new(zy_int kind) {
    zy_list* l = (zy_list*)malloc(sizeof(zy_list));
    if (!l) zy_panic("内存不够了");
    l->kind = kind;
    l->esize = (kind == 3) ? (zy_int)sizeof(zy_str)
             : (kind == 2) ? (zy_int)sizeof(double)
             : (zy_int)sizeof(zy_int);
    l->len = 0;
    l->cap = 8;
    l->data = malloc((size_t)(l->cap * l->esize));
    if (!l->data) zy_panic("内存不够了");
    return l;
}

static void zy_list_grow(zy_list* l) {
    if (l->len < l->cap) return;
    l->cap = l->cap ? l->cap * 2 : 8;
    l->data = realloc(l->data, (size_t)(l->cap * l->esize));
    if (!l->data) zy_panic("内存不够了");
}

static char* zy_slot(zy_list* l, zy_int i) {
    char msg[160];
    if (!l) zy_panic("列表还没有创建");
    if (i < 0) i += l->len;
    if (i < 0 || i >= l->len) {
        snprintf(msg, sizeof msg, "下标 %s 超出范围（一共 %s 格，从 0 数到 %s）",
                 zy_i64_str(i), zy_i64_str(l->len), zy_i64_str(l->len - 1));
        zy_panic(msg);
    }
    return (char*)l->data + i * l->esize;
}

static zy_int zy_get_int(zy_list* l, zy_int i) { return *(zy_int*)zy_slot(l, i); }
static double zy_get_num(zy_list* l, zy_int i) { return *(double*)zy_slot(l, i); }
static zy_str zy_get_str(zy_list* l, zy_int i) { return *(zy_str*)zy_slot(l, i); }

static void zy_set_int(zy_list* l, zy_int i, zy_int v) { *(zy_int*)zy_slot(l, i) = v; }
static void zy_set_num(zy_list* l, zy_int i, double v) { *(double*)zy_slot(l, i) = v; }
static void zy_set_str(zy_list* l, zy_int i, zy_str v) { *(zy_str*)zy_slot(l, i) = v; }

static void* zy_push_slot(zy_list* l) {
    zy_list_grow(l);
    return (void*)((char*)l->data + l->len * l->esize);
}

static void zy_push_int(zy_list* l, zy_int v) {
    *(zy_int*)zy_push_slot(l) = v;
    l->len++;
}

static void zy_push_num(zy_list* l, double v) {
    *(double*)zy_push_slot(l) = v;
    l->len++;
}

static void zy_push_str(zy_list* l, zy_str v) {
    *(zy_str*)zy_push_slot(l) = v;
    l->len++;
}

static zy_list* zy_list_lit_int(zy_int n, ...) {
    zy_list* l = zy_list_new(1);
    va_list ap;
    zy_int i;
    va_start(ap, n);
    for (i = 0; i < n; i++) zy_push_int(l, va_arg(ap, zy_int));
    va_end(ap);
    return l;
}

static zy_list* zy_list_lit_num(zy_int n, ...) {
    zy_list* l = zy_list_new(2);
    va_list ap;
    zy_int i;
    va_start(ap, n);
    for (i = 0; i < n; i++) zy_push_num(l, va_arg(ap, double));
    va_end(ap);
    return l;
}

static zy_list* zy_list_lit_str(zy_int n, ...) {
    zy_list* l = zy_list_new(3);
    va_list ap;
    zy_int i;
    va_start(ap, n);
    for (i = 0; i < n; i++) zy_push_str(l, va_arg(ap, zy_str));
    va_end(ap);
    return l;
}

static zy_int zy_list_length(zy_list* l) { return l ? l->len : 0; }

static void zy_list_del(zy_list* l, zy_int i) {
    char* base = (char*)l->data;
    zy_int idx;
    zy_slot(l, i);                 /* 先做越界检查 */
    if (i < 0) i += l->len;
    idx = i;
    memmove(base + idx * l->esize, base + (idx + 1) * l->esize,
            (size_t)((l->len - idx - 1) * l->esize));
    l->len--;
}

static zy_int zy_list_index_of(zy_list* l, zy_int kind, zy_int iv, double dv, zy_str sv) {
    zy_int i;
    if (!l) return -1;
    for (i = 0; i < l->len; i++) {
        if (kind == 1 && *(zy_int*)zy_slot(l, i) == iv) return i;
        if (kind == 2 && *(double*)zy_slot(l, i) == dv) return i;
        if (kind == 3 && zy_text_eq(*(zy_str*)zy_slot(l, i), sv)) return i;
    }
    return -1;
}

static zy_int zy_list_contains(zy_list* l, zy_int kind, zy_int iv, double dv, zy_str sv) {
    return zy_list_index_of(l, kind, iv, dv, sv) >= 0;
}

static void zy_list_reverse(zy_list* l) {
    zy_int i;
    char tmp[64];
    char* base;
    if (!l || l->len < 2) return;
    base = (char*)l->data;
    for (i = 0; i < l->len / 2; i++) {
        memcpy(tmp, base + i * l->esize, (size_t)l->esize);
        memcpy(base + i * l->esize, base + (l->len - 1 - i) * l->esize, (size_t)l->esize);
        memcpy(base + (l->len - 1 - i) * l->esize, tmp, (size_t)l->esize);
    }
}

static void zy_list_shuffle(zy_list* l) {
    zy_int i, j;
    char tmp[64];
    char* base;
    if (!l || l->len < 2) return;
    base = (char*)l->data;
    for (i = l->len - 1; i > 0; i--) {
        j = (zy_int)(rand() % (i + 1));
        memcpy(tmp, base + i * l->esize, (size_t)l->esize);
        memcpy(base + i * l->esize, base + j * l->esize, (size_t)l->esize);
        memcpy(base + j * l->esize, tmp, (size_t)l->esize);
    }
}

static int zy_cmp_int(const void* a, const void* b) {
    zy_int x = *(const zy_int*)a;
    zy_int y = *(const zy_int*)b;
    return x < y ? -1 : (x > y ? 1 : 0);
}

static int zy_cmp_num(const void* a, const void* b) {
    double x = *(const double*)a;
    double y = *(const double*)b;
    return x < y ? -1 : (x > y ? 1 : 0);
}

static int zy_cmp_str(const void* a, const void* b) {
    return (int)zy_text_cmp(*(const zy_str*)a, *(const zy_str*)b);
}

static void zy_list_sort(zy_list* l, zy_int desc) {
    if (!l || l->len < 2) return;
    if (l->kind == 1) qsort(l->data, (size_t)l->len, sizeof(zy_int), zy_cmp_int);
    else if (l->kind == 2) qsort(l->data, (size_t)l->len, sizeof(double), zy_cmp_num);
    else qsort(l->data, (size_t)l->len, sizeof(zy_str), zy_cmp_str);
    if (desc) zy_list_reverse(l);
}

static zy_int zy_list_sum_int(zy_list* l) {
    zy_int i, s = 0;
    if (!l) return 0;
    for (i = 0; i < l->len; i++) s += *(zy_int*)zy_slot(l, i);
    return s;
}

static double zy_list_sum_num(zy_list* l) {
    zy_int i;
    double s = 0;
    if (!l) return 0;
    for (i = 0; i < l->len; i++) {
        s += (l->kind == 1) ? (double)*(zy_int*)zy_slot(l, i) : *(double*)zy_slot(l, i);
    }
    return s;
}

static zy_list* zy_list_slice(zy_list* l, zy_int a, zy_int b, zy_int has_a, zy_int has_b) {
    zy_list* out = zy_list_new(l->kind);
    zy_int i, n = l->len;
    if (!has_a) a = 0;
    if (!has_b) b = n;
    if (a < 0) a += n;
    if (b < 0) b += n;
    if (a < 0) a = 0;
    if (b > n) b = n;
    for (i = a; i < b; i++) {
        if (l->kind == 1) zy_push_int(out, *(zy_int*)zy_slot(l, i));
        else if (l->kind == 2) zy_push_num(out, *(double*)zy_slot(l, i));
        else zy_push_str(out, *(zy_str*)zy_slot(l, i));
    }
    return out;
}

static zy_str zy_list_text(zy_list* l) {
    zy_int i;
    zy_str out;
    if (!l) return zy_str_dup("[]");
    out = zy_str_dup("[");
    for (i = 0; i < l->len; i++) {
        if (i) out = zy_cat(out, ", ");
        if (l->kind == 1) out = zy_cat(out, zy_fmt_int(*(zy_int*)zy_slot(l, i)));
        else if (l->kind == 2) out = zy_cat(out, zy_fmt_num(*(double*)zy_slot(l, i)));
        else out = zy_cat(out, *(zy_str*)zy_slot(l, i));
    }
    return zy_cat(out, "]");
}

/* ---------------- 输入 / 随机 / 区间 ---------------- */
static zy_str zy_input(const char* prompt) {
    size_t cap = 64, len = 0;
    char* buf = (char*)malloc(cap);
    int ch;
    if (prompt) {
        fputs(prompt, stdout);
        fflush(stdout);
    }
    buf[0] = 0;
    while ((ch = fgetc(stdin)) != EOF && ch != '\n') {
        if (ch == '\r') continue;
        if (len + 2 >= cap) {
            cap *= 2;
            buf = (char*)realloc(buf, cap);
        }
        buf[len++] = (char)ch;
        buf[len] = 0;
    }
    return buf;
}

static zy_int zy_rand(zy_int lo, zy_int hi) {
    if (hi < lo) {
        zy_int t = lo;
        lo = hi;
        hi = t;
    }
    if (hi == lo) return lo;
    return lo + (zy_int)(rand() % (hi - lo + 1));
}

static zy_list* zy_range(zy_int start, zy_int stop, zy_int step) {
    zy_list* l = zy_list_new(1);
    zy_int i;
    if (step == 0) zy_panic("范围的步长不能是 0");
    if (step > 0) for (i = start; i < stop; i += step) zy_push_int(l, i);
    else for (i = start; i > stop; i += step) zy_push_int(l, i);
    return l;
}

/* ==================== 运行时结束 ==================== */
"""
