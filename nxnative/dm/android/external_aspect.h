#pragma once
#include <math.h>

static inline void dm_fit_picture(int sw, int sh, int cw, int ch, double physical_over_logical, int out[4]) {
    if (!isfinite(physical_over_logical) || physical_over_logical < 0.25 || physical_over_logical > 4.0) physical_over_logical = 1.0;
    double corrected = cw / physical_over_logical;
    double scale = fmin(sw / corrected, (double)sh / ch);
    int w = (int)(corrected * scale), h = (int)(ch * scale);
    out[0] = (sw - w) / 2; out[1] = (sh - h) / 2; out[2] = w; out[3] = h;
}
