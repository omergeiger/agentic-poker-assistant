/* equity_core: exact and fixed-seed Monte Carlo Texas Hold'em equity helper.
   Own implementation (separate from scripts/verify_equity.c, which stays the independent reference).
   Card id = rank*4 + suit, rank 0..12 = 2..A, suit 0..3 = c,d,h,s. Every subcommand prints ONE JSON line.
   Subcommands:
     eval7 <7 cards>                          category and score of the best 5 of 7
     hvh <hero 2> <villain 2> [board 0-5]     exact enumeration of the remaining boards
     class_hh <A> <B> [part nparts]           suit-averaged exact, classes like AKo QQ 76s; counts are summed over suit pairs
     rand_class <hand> <trials> <seed>        class vs one random hand, fixed seed, own PRNG
     cats7 [part nparts]                      7-card category counts over all C(52,7) hands (c0 % nparts == part)
     hvr <seed> <trials> <hero 2> <nb> [board nb] <nv> [villain pairs, 2 cards each]
                                              hero vs a range of explicit villain combos (equal weight each);
                                              nb >= 3: exact enumeration of every combo and board (seed, trials unused);
                                              nb == 0: fixed-seed Monte Carlo, `trials` random (combo, board) draws
   Build: cc -O2 -o equity_core equity_core.c */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>

static const char *RK = "23456789TJQKA", *ST = "cdhs";
static int STRAIGHT_TOP[8192]; /* highest card of a straight in a 13-bit rank mask, -1 none; wheel top = 3 */

static void init_tables(void) {
    for (int m = 0; m < 8192; m++) {
        int top = -1;
        for (int t = 12; t >= 4; t--) {
            int w = 0x1F << (t - 4);
            if ((m & w) == w) { top = t; break; }
        }
        if (top < 0 && (m & 0x100F) == 0x100F) top = 3;
        STRAIGHT_TOP[m] = top;
    }
}

static inline int top_ranks(unsigned mask, int n, int v) {
    for (int r = 12; r >= 0 && n > 0; r--)
        if (mask >> r & 1) { v = (v << 4) | r; n--; }
    return v;
}

/* score: category<<20 | tiebreak nibbles. Categories: 0 high 1 pair 2 two pair 3 trips 4 straight 5 flush 6 full house 7 quads 8 straight flush */
static int score7(const int *c) {
    int rc[13] = {0}, sc[4] = {0};
    unsigned sm[4] = {0}, all = 0;
    for (int i = 0; i < 7; i++) {
        int r = c[i] >> 2, s = c[i] & 3;
        rc[r]++; sc[s]++; sm[s] |= 1u << r; all |= 1u << r;
    }
    for (int s = 0; s < 4; s++) {
        if (sc[s] >= 5) {
            int t = STRAIGHT_TOP[sm[s]];
            if (t >= 0) return (8 << 20) | t;
            return (5 << 20) | top_ranks(sm[s], 5, 0);
        }
    }
    int quad = -1, trip = -1, trip2 = -1, p1 = -1, p2 = -1;
    for (int r = 12; r >= 0; r--) {
        int n = rc[r];
        if (n == 4) { if (quad < 0) quad = r; }
        else if (n == 3) { if (trip < 0) trip = r; else if (trip2 < 0) trip2 = r; }
        else if (n == 2) { if (p1 < 0) p1 = r; else if (p2 < 0) p2 = r; }
    }
    if (quad >= 0) {
        unsigned rest = all & ~(1u << quad);
        return (7 << 20) | (quad << 4) | top_ranks(rest, 1, 0);
    }
    if (trip >= 0) {
        int pr = p1 > trip2 ? p1 : trip2;
        if (pr >= 0) return (6 << 20) | (trip << 4) | pr;
    }
    int t = STRAIGHT_TOP[all];
    if (t >= 0) return (4 << 20) | t;
    if (trip >= 0) {
        unsigned rest = all & ~(1u << trip);
        return (3 << 20) | top_ranks(rest, 2, trip);
    }
    if (p1 >= 0 && p2 >= 0) {
        unsigned rest = all & ~(1u << p1) & ~(1u << p2);
        return (2 << 20) | (((p1 << 4) | p2) << 4) | top_ranks(rest, 1, 0);
    }
    if (p1 >= 0) {
        unsigned rest = all & ~(1u << p1);
        return (1 << 20) | top_ranks(rest, 3, p1);
    }
    return top_ranks(all, 5, 0);
}

static int card(const char *s) {
    const char *r = strchr(RK, s[0]), *t = strchr(ST, s[1]);
    if (!r || !t || !s[0] || !s[1]) { fprintf(stderr, "bad card %s\n", s); exit(2); }
    return (int)(r - RK) * 4 + (int)(t - ST);
}

static const char *CATN[9] = {"high_card", "pair", "two_pair", "trips", "straight", "flush", "full_house", "quads", "straight_flush"};

/* enumerate all completions of `board` (nb cards) and tally hero/villain results */
static void enum_boards(const int *hero, const int *vil, const int *board, int nb, long *W, long *T, long *L) {
    int used[52] = {0};
    used[hero[0]] = used[hero[1]] = used[vil[0]] = used[vil[1]] = 1;
    for (int i = 0; i < nb; i++) used[board[i]] = 1;
    int d[52], n = 0;
    for (int i = 0; i < 52; i++) if (!used[i]) d[n++] = i;
    int need = 5 - nb;
    int A[7] = {hero[0], hero[1]}, B[7] = {vil[0], vil[1]};
    for (int i = 0; i < nb; i++) A[2 + i] = B[2 + i] = board[i];
    int idx[5];
    long w = 0, t = 0, l = 0;
    /* iterative combination enumeration over d[0..n) choose need */
    if (need == 0) {
        int sa = score7(A), sb = score7(B);
        if (sa > sb) w++; else if (sa < sb) l++; else t++;
    } else {
        for (int i = 0; i < need; i++) idx[i] = i;
        for (;;) {
            for (int i = 0; i < need; i++) A[2 + nb + i] = B[2 + nb + i] = d[idx[i]];
            int sa = score7(A), sb = score7(B);
            if (sa > sb) w++; else if (sa < sb) l++; else t++;
            int k = need - 1;
            while (k >= 0 && idx[k] == n - need + k) k--;
            if (k < 0) break;
            idx[k]++;
            for (int j = k + 1; j < need; j++) idx[j] = idx[j - 1] + 1;
        }
    }
    *W += w; *T += t; *L += l;
}

static int rankidx(char ch) {
    const char *r = strchr(RK, ch);
    if (!r || !ch) { fprintf(stderr, "bad rank %c\n", ch); exit(2); }
    return (int)(r - RK);
}

/* iterate all suit assignments of a class; calls fn with the two card ids. Returns count via callback */
typedef void (*pair_cb)(int a, int b, void *ctx);
static void each_class_combo(const char *h, pair_cb fn, void *ctx) {
    int r0 = rankidx(h[0]), r1 = rankidx(h[1]);
    char t = h[2];
    for (int s0 = 0; s0 < 4; s0++)
        for (int s1 = 0; s1 < 4; s1++) {
            if (r0 == r1) { if (!(s0 < s1)) continue; }
            else if (t == 's') { if (s0 != s1) continue; }
            else if (t == 'o') { if (s0 == s1) continue; }
            else { fprintf(stderr, "bad class %s\n", h); exit(2); }
            fn(r0 * 4 + s0, r1 * 4 + s1, ctx);
        }
}

static void norm_class(const char *in, char *out) {
    int n = (int)strlen(in);
    if (n == 2 && in[0] == in[1]) { out[0] = in[0]; out[1] = in[1]; out[2] = 'p'; out[3] = 0; return; }
    if (n == 3 && in[0] == in[1]) { out[0] = in[0]; out[1] = in[1]; out[2] = 'p'; out[3] = 0; return; }
    if (n != 3) { fprintf(stderr, "bad class %s\n", in); exit(2); }
    strcpy(out, in);
}

struct hh_ctx { int xs[200][2]; int nx; int ys[200][2]; int ny; };
static void collect_x(int a, int b, void *c) { struct hh_ctx *k = c; k->xs[k->nx][0] = a; k->xs[k->nx][1] = b; k->nx++; }
static void collect_y(int a, int b, void *c) { struct hh_ctx *k = c; k->ys[k->ny][0] = a; k->ys[k->ny][1] = b; k->ny++; }

static void cmd_class_hh(const char *x, const char *y, int part, int nparts) {
    struct hh_ctx k; k.nx = k.ny = 0;
    char nx[4], ny[4];
    norm_class(x, nx); norm_class(y, ny);
    each_class_combo(nx, collect_x, &k);
    each_class_combo(ny, collect_y, &k);
    long W = 0, T = 0, L = 0, pairs = 0, counter = 0;
    for (int i = 0; i < k.nx; i++)
        for (int j = 0; j < k.ny; j++) {
            int *a = k.xs[i], *b = k.ys[j];
            if (a[0] == b[0] || a[0] == b[1] || a[1] == b[0] || a[1] == b[1]) continue;
            if ((counter++ % nparts) != part) continue;
            enum_boards(a, b, NULL, 0, &W, &T, &L);
            pairs++;
        }
    printf("{\"pairs\": %ld, \"win\": %ld, \"tie\": %ld, \"lose\": %ld}\n", pairs, W, T, L);
}

/* ---- PRNG: splitmix64 seeding + xorshift64* (in-file, independent of libc) ---- */
static uint64_t RS;
static uint64_t splitmix(uint64_t *z) {
    uint64_t x = (*z += 0x9E3779B97F4A7C15ULL);
    x = (x ^ (x >> 30)) * 0xBF58476D1CE4E5B9ULL;
    x = (x ^ (x >> 27)) * 0x94D049BB133111EBULL;
    return x ^ (x >> 31);
}
static inline uint64_t rnd(void) {
    RS ^= RS >> 12; RS ^= RS << 25; RS ^= RS >> 27;
    return RS * 0x2545F4914F6CDD1DULL;
}
/* uniform in [0, n) without modulo bias (multiply-high with rejection) */
static inline unsigned below(unsigned n) {
    for (;;) {
        __uint128_t m = (__uint128_t)rnd() * n;
        uint64_t lo = (uint64_t)m;
        if (lo >= n || lo >= (uint64_t)(-(uint64_t)n) % n) return (unsigned)(m >> 64);
    }
}

static void cmd_rand_class(const char *h, long trials, uint64_t seed) {
    char nh[4]; norm_class(h, nh);
    int r0 = rankidx(nh[0]), r1 = rankidx(nh[1]);
    char t = nh[2];
    uint64_t z = seed; RS = splitmix(&z); if (!RS) RS = 1;
    long win = 0, tie = 0;
    for (long it = 0; it < trials; it++) {
        int s0, s1;
        for (;;) {
            s0 = (int)below(4); s1 = (int)below(4);
            if (r0 == r1) { if (s0 != s1) break; }
            else if (t == 's') { if (s0 == s1) break; }
            else { if (s0 != s1) break; }
        }
        int h0 = r0 * 4 + s0, h1 = r1 * 4 + s1;
        int deck[52], n = 0;
        for (int i = 0; i < 52; i++) if (i != h0 && i != h1) deck[n++] = i;
        int pick[7];
        for (int i = 0; i < 7; i++) {
            int j = i + (int)below((unsigned)(n - i));
            int tmp = deck[i]; deck[i] = deck[j]; deck[j] = tmp;
            pick[i] = deck[i];
        }
        int A[7] = {h0, h1, pick[2], pick[3], pick[4], pick[5], pick[6]};
        int B[7] = {pick[0], pick[1], pick[2], pick[3], pick[4], pick[5], pick[6]};
        int sa = score7(A), sb = score7(B);
        if (sa > sb) win++; else if (sa == sb) tie++;
    }
    printf("{\"trials\": %ld, \"win\": %ld, \"tie\": %ld}\n", trials, win, tie);
}

static void cmd_cats7(int part, int nparts) {
    long cnt[9] = {0};
    int c[7];
    for (c[0] = 0; c[0] < 52; c[0]++) {
        if (c[0] % nparts != part) continue;
        for (c[1] = c[0] + 1; c[1] < 52; c[1]++)
        for (c[2] = c[1] + 1; c[2] < 52; c[2]++)
        for (c[3] = c[2] + 1; c[3] < 52; c[3]++)
        for (c[4] = c[3] + 1; c[4] < 52; c[4]++)
        for (c[5] = c[4] + 1; c[5] < 52; c[5]++)
        for (c[6] = c[5] + 1; c[6] < 52; c[6]++) cnt[score7(c) >> 20]++;
    }
    printf("{");
    for (int i = 0; i < 9; i++) printf("\"%s\": %ld%s", CATN[i], cnt[i], i < 8 ? ", " : "");
    printf("}\n");
}

/* hero vs a list of explicit villain combos. nb >= 3: exact over every non-conflicting combo and every board.
   nb == 0: Monte Carlo, each trial draws one non-conflicting combo uniformly, then a random 5-card board. */
static int cmd_hvr(uint64_t seed, long trials, const int *hero, const int *board, int nb, int (*vs)[2], int nv) {
    int blocked[52] = {0};
    blocked[hero[0]] = blocked[hero[1]] = 1;
    for (int i = 0; i < nb; i++) blocked[board[i]] = 1;
    int ok[1400], nok = 0;
    for (int i = 0; i < nv; i++)
        if (!blocked[vs[i][0]] && !blocked[vs[i][1]] && vs[i][0] != vs[i][1]) ok[nok++] = i;
    if (nok == 0) { fprintf(stderr, "no villain combo is possible with these cards\n"); return 2; }
    long W = 0, T = 0, L = 0;
    if (nb >= 3) {
        for (int k = 0; k < nok; k++) enum_boards(hero, vs[ok[k]], board, nb, &W, &T, &L);
        printf("{\"method\": \"exact\", \"combos\": %d, \"boards\": %ld, \"win\": %ld, \"tie\": %ld, \"lose\": %ld}\n",
               nok, W + T + L, W, T, L);
        return 0;
    }
    uint64_t z = seed; RS = splitmix(&z); if (!RS) RS = 1;
    for (long it = 0; it < trials; it++) {
        const int *v = vs[ok[below((unsigned)nok)]];
        int deck[52], n = 0;
        for (int i = 0; i < 52; i++) if (i != hero[0] && i != hero[1] && i != v[0] && i != v[1]) deck[n++] = i;
        int pick[5];
        for (int i = 0; i < 5; i++) {
            int j = i + (int)below((unsigned)(n - i));
            int tmp = deck[i]; deck[i] = deck[j]; deck[j] = tmp;
            pick[i] = deck[i];
        }
        int A[7] = {hero[0], hero[1], pick[0], pick[1], pick[2], pick[3], pick[4]};
        int B[7] = {v[0], v[1], pick[0], pick[1], pick[2], pick[3], pick[4]};
        int sa = score7(A), sb = score7(B);
        if (sa > sb) W++; else if (sa == sb) T++; else L++;
    }
    printf("{\"method\": \"monte_carlo\", \"combos\": %d, \"trials\": %ld, \"win\": %ld, \"tie\": %ld, \"lose\": %ld}\n",
           nok, trials, W, T, L);
    return 0;
}

int main(int argc, char **argv) {
    init_tables();
    if (argc < 2) { fprintf(stderr, "usage: equity_core <cmd> ...\n"); return 2; }
    const char *cmd = argv[1];
    if (!strcmp(cmd, "eval7") && argc == 9) {
        int c[7];
        for (int i = 0; i < 7; i++) c[i] = card(argv[2 + i]);
        int s = score7(c);
        printf("{\"category\": \"%s\", \"category_id\": %d, \"score\": %d}\n", CATN[s >> 20], s >> 20, s);
        return 0;
    }
    if (!strcmp(cmd, "hvh") && argc >= 6 && argc <= 11) {
        int hero[2] = {card(argv[2]), card(argv[3])}, vil[2] = {card(argv[4]), card(argv[5])};
        int board[5], nb = argc - 6;
        for (int i = 0; i < nb; i++) board[i] = card(argv[6 + i]);
        int seen[52] = {0};
        int all[9] = {hero[0], hero[1], vil[0], vil[1]};
        for (int i = 0; i < nb; i++) all[4 + i] = board[i];
        for (int i = 0; i < 4 + nb; i++) { if (seen[all[i]]) { fprintf(stderr, "duplicate card\n"); return 2; } seen[all[i]] = 1; }
        long W = 0, T = 0, L = 0;
        enum_boards(hero, vil, board, nb, &W, &T, &L);
        printf("{\"boards\": %ld, \"win\": %ld, \"tie\": %ld, \"lose\": %ld}\n", W + T + L, W, T, L);
        return 0;
    }
    if (!strcmp(cmd, "hvr") && argc >= 8) {
        uint64_t seed = strtoull(argv[2], NULL, 10);
        long trials = atol(argv[3]);
        int hero[2] = {card(argv[4]), card(argv[5])};
        int nb = atoi(argv[6]);
        if (nb != 0 && (nb < 3 || nb > 5)) { fprintf(stderr, "board must have 0 or 3-5 cards\n"); return 2; }
        if (argc < 8 + nb) { fprintf(stderr, "bad arguments\n"); return 2; }
        int board[5];
        for (int i = 0; i < nb; i++) board[i] = card(argv[7 + i]);
        int nv = atoi(argv[7 + nb]);
        if (nv < 1 || nv > 1400 || argc != 8 + nb + 2 * nv) { fprintf(stderr, "bad villain list\n"); return 2; }
        if (nb == 0 && trials < 1) { fprintf(stderr, "trials must be positive\n"); return 2; }
        static int vs[1400][2];
        for (int i = 0; i < nv; i++) { vs[i][0] = card(argv[8 + nb + 2 * i]); vs[i][1] = card(argv[9 + nb + 2 * i]); }
        int seen[52] = {0};
        int all[7] = {hero[0], hero[1]};
        for (int i = 0; i < nb; i++) all[2 + i] = board[i];
        for (int i = 0; i < 2 + nb; i++) { if (seen[all[i]]) { fprintf(stderr, "duplicate card\n"); return 2; } seen[all[i]] = 1; }
        return cmd_hvr(seed, trials, hero, board, nb, vs, nv);
    }
    if (!strcmp(cmd, "class_hh") && (argc == 4 || argc == 6)) {
        int part = argc == 6 ? atoi(argv[4]) : 0, nparts = argc == 6 ? atoi(argv[5]) : 1;
        if (nparts < 1 || part < 0 || part >= nparts) return 2;
        cmd_class_hh(argv[2], argv[3], part, nparts);
        return 0;
    }
    if (!strcmp(cmd, "rand_class") && argc == 5) {
        cmd_rand_class(argv[2], atol(argv[3]), strtoull(argv[4], NULL, 10));
        return 0;
    }
    if (!strcmp(cmd, "cats7") && (argc == 2 || argc == 4)) {
        int part = argc == 4 ? atoi(argv[2]) : 0, nparts = argc == 4 ? atoi(argv[3]) : 1;
        if (nparts < 1 || part < 0 || part >= nparts) return 2;
        cmd_cats7(part, nparts);
        return 0;
    }
    fprintf(stderr, "bad arguments\n");
    return 2;
}
