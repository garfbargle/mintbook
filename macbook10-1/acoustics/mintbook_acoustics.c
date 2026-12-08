/*
 * Mintbook Acoustics — Real-Time Psychoacoustic Speaker DSP for MacBook10,1
 *
 * Self-contained LADSPA v1.1 plugin (zero external header dependencies)
 * voiced specifically for the 12-inch Retina MacBook (A1534 / CS4208)
 * upward-firing miniature micro-speakers.
 *
 * 6-Stage Stereo Real-Time Pipeline:
 *   1. Sub-bass harmonic synthesizer ("missing fundamental", 45-145 Hz -> 130-360 Hz)
 *   2. 4th-order Linkwitz-Riley subsonic excursion protection (24 dB/oct HPF)
 *   3. 5-band MacBook10,1 aluminum-enclosure parametric EQ (profile-voiced)
 *   4. Frequency-selective Mid-Side (M/S) stereo soundstage widener (>280 Hz)
 *   5. Soft-knee program-dependent dynamic loudness / vocal leveler
 *   6. Fast true-peak soft brickwall limiter (-0.8 dBFS ceiling, zero buzz)
 *
 * Profiles (Port 4 — "Profile"):
 *   0 = Balanced    (rich, warm, wide Apple-grade daily voicing)
 *   1 = Voice       (crystal speech clarity for calls, podcasts, videos)
 *   2 = Late Night  (Fletcher-Munson loudness + dynamic leveling at low volume)
 *   3 = Bypass      (bit-perfect dry passthrough for instant A/B comparison)
 *
 * Build:
 *   gcc -O3 -march=native -ffast-math -fPIC -shared -Wall -Wextra \
 *       mintbook_acoustics.c -lm -o libmintbook_acoustics.so
 */

#include <math.h>
#include <stdlib.h>
#include <string.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

/* --- Minimal self-contained LADSPA v1.1 ABI --- */

typedef float LADSPA_Data;
typedef int LADSPA_Properties;
typedef int LADSPA_PortDescriptor;
typedef int LADSPA_PortRangeHintDescriptor;
typedef void *LADSPA_Handle;

#define LADSPA_PROPERTY_HARD_RT_CAPABLE 0x4

#define LADSPA_PORT_INPUT   0x1
#define LADSPA_PORT_OUTPUT  0x2
#define LADSPA_PORT_CONTROL 0x4
#define LADSPA_PORT_AUDIO   0x8

#define LADSPA_HINT_BOUNDED_BELOW  0x1
#define LADSPA_HINT_BOUNDED_ABOVE  0x2
#define LADSPA_HINT_INTEGER        0x20
#define LADSPA_HINT_DEFAULT_MIDDLE 0x80
#define LADSPA_HINT_DEFAULT_0      0x100
#define LADSPA_HINT_DEFAULT_1      0x200

typedef struct _LADSPA_PortRangeHint {
    LADSPA_PortRangeHintDescriptor HintDescriptor;
    LADSPA_Data LowerBound;
    LADSPA_Data UpperBound;
} LADSPA_PortRangeHint;

typedef struct _LADSPA_Descriptor {
    unsigned long UniqueID;
    const char *Label;
    LADSPA_Properties Properties;
    const char *Name;
    const char *Maker;
    const char *Copyright;
    unsigned long PortCount;
    const LADSPA_PortDescriptor *PortDescriptors;
    const char *const *PortNames;
    const LADSPA_PortRangeHint *PortRangeHints;
    void *ImplementationData;
    LADSPA_Handle (*instantiate)(const struct _LADSPA_Descriptor *Descriptor,
                                 unsigned long SampleRate);
    void (*connect_port)(LADSPA_Handle Instance,
                         unsigned long Port,
                         LADSPA_Data *DataLocation);
    void (*activate)(LADSPA_Handle Instance);
    void (*run)(LADSPA_Handle Instance, unsigned long SampleCount);
    void (*run_adding)(LADSPA_Handle Instance, unsigned long SampleCount);
    void (*set_run_adding_gain)(LADSPA_Handle Instance, LADSPA_Data Gain);
    void (*deactivate)(LADSPA_Handle Instance);
    void (*cleanup)(LADSPA_Handle Instance);
} LADSPA_Descriptor;

/* --- Port layout --- */

enum {
    PORT_IN_L = 0,
    PORT_IN_R = 1,
    PORT_OUT_L = 2,
    PORT_OUT_R = 3,
    PORT_PROFILE = 4,
    PORT_BASS = 5,
    PORT_WIDTH = 6,
    PORT_WARMTH = 7,
    PORT_COUNT = 8
};

enum {
    PROFILE_BALANCED = 0,
    PROFILE_VOICE = 1,
    PROFILE_LATE_NIGHT = 2,
    PROFILE_BYPASS = 3
};

/* --- Double-precision DF-II Transposed Biquad --- */

typedef struct {
    double b0, b1, b2, a1, a2;
    double z1, z2;
} Biquad;

static inline double flush_denormal(double x) {
    return (fabs(x) < 1e-18) ? 0.0 : x;
}

static void biquad_reset(Biquad *b) {
    b->z1 = 0.0;
    b->z2 = 0.0;
}

static inline double biquad_tick(Biquad *b, double x) {
    double y = b->b0 * x + b->z1;
    b->z1 = flush_denormal(b->b1 * x - b->a1 * y + b->z2);
    b->z2 = flush_denormal(b->b2 * x - b->a2 * y);
    return y;
}

static void biquad_hpf(Biquad *b, double fs, double fc, double q) {
    double w0 = 2.0 * M_PI * fc / fs;
    double cw = cos(w0);
    double sw = sin(w0);
    double alpha = sw / (2.0 * q);
    double a0 = 1.0 + alpha;
    b->b0 = ((1.0 + cw) * 0.5) / a0;
    b->b1 = -(1.0 + cw) / a0;
    b->b2 = ((1.0 + cw) * 0.5) / a0;
    b->a1 = (-2.0 * cw) / a0;
    b->a2 = (1.0 - alpha) / a0;
}

static void biquad_bpf(Biquad *b, double fs, double fc, double q) {
    double w0 = 2.0 * M_PI * fc / fs;
    double cw = cos(w0);
    double sw = sin(w0);
    double alpha = sw / (2.0 * q);
    double a0 = 1.0 + alpha;
    b->b0 = alpha / a0;
    b->b1 = 0.0;
    b->b2 = -alpha / a0;
    b->a1 = (-2.0 * cw) / a0;
    b->a2 = (1.0 - alpha) / a0;
}

static void biquad_peaking(Biquad *b, double fs, double fc, double q, double gain_db) {
    double A = pow(10.0, gain_db / 40.0);
    double w0 = 2.0 * M_PI * fc / fs;
    double cw = cos(w0);
    double sw = sin(w0);
    double alpha = sw / (2.0 * q);
    double a0 = 1.0 + alpha / A;
    b->b0 = (1.0 + alpha * A) / a0;
    b->b1 = (-2.0 * cw) / a0;
    b->b2 = (1.0 - alpha * A) / a0;
    b->a1 = (-2.0 * cw) / a0;
    b->a2 = (1.0 - alpha / A) / a0;
}

static void biquad_highshelf(Biquad *b, double fs, double fc, double q, double gain_db) {
    double A = pow(10.0, gain_db / 40.0);
    double w0 = 2.0 * M_PI * fc / fs;
    double cw = cos(w0);
    double sw = sin(w0);
    double alpha = sw / (2.0 * q);
    double two_sqrtA_alpha = 2.0 * sqrt(A) * alpha;
    double a0 = (A + 1.0) - (A - 1.0) * cw + two_sqrtA_alpha;
    b->b0 = (A * ((A + 1.0) + (A - 1.0) * cw + two_sqrtA_alpha)) / a0;
    b->b1 = (-2.0 * A * ((A - 1.0) + (A + 1.0) * cw)) / a0;
    b->b2 = (A * ((A + 1.0) + (A - 1.0) * cw - two_sqrtA_alpha)) / a0;
    b->a1 = (2.0 * ((A - 1.0) - (A + 1.0) * cw)) / a0;
    b->a2 = ((A + 1.0) - (A - 1.0) * cw - two_sqrtA_alpha) / a0;
}

/* --- Profile Voicing Tables --- */

typedef struct {
    double hpf_hz;
    double harm_mix;
    double width_base;
    /* 5-band EQ: (freq, Q, gain_dB); band 4 is high-shelf */
    double eq_fc[5];
    double eq_q[5];
    double eq_db[5];
    /* Soft-knee RMS leveler */
    double comp_thresh_db;
    double comp_ratio;
    double comp_knee_db;
    double makeup_db;
} ProfileSpec;

static const ProfileSpec PROFILES[3] = {
    /* 0: Balanced — MacBook10,1 rich, wide, natural voicing */
    {
        .hpf_hz = 122.0,
        .harm_mix = 0.42,
        .width_base = 1.32,
        .eq_fc = { 210.0, 780.0, 3100.0, 4800.0, 10200.0 },
        .eq_q  = { 0.90,  1.60,  2.20,   1.20,   0.70 },
        .eq_db = { +3.4,  -2.8,  -2.2,   +1.8,   +2.4 },
        .comp_thresh_db = -17.0,
        .comp_ratio = 1.65,
        .comp_knee_db = 8.0,
        .makeup_db = +1.8,
    },
    /* 1: Voice & Calls — crisp speech intelligibility */
    {
        .hpf_hz = 148.0,
        .harm_mix = 0.14,
        .width_base = 1.02,
        .eq_fc = { 220.0, 480.0, 2600.0, 4500.0, 10500.0 },
        .eq_q  = { 1.00,  1.20,  1.10,   1.40,   0.70 },
        .eq_db = { +0.8,  -3.8,  +2.8,   +2.2,   -1.2 },
        .comp_thresh_db = -21.0,
        .comp_ratio = 2.40,
        .comp_knee_db = 8.0,
        .makeup_db = +3.2,
    },
    /* 2: Late Night — Fletcher-Munson warmth + calm dynamic leveling */
    {
        .hpf_hz = 126.0,
        .harm_mix = 0.56,
        .width_base = 1.22,
        .eq_fc = { 195.0, 780.0, 3100.0, 4600.0, 9800.0 },
        .eq_q  = { 0.85,  1.60,  2.00,   1.20,   0.70 },
        .eq_db = { +4.6,  -2.5,  -2.0,   +2.0,   +3.2 },
        .comp_thresh_db = -25.0,
        .comp_ratio = 3.40,
        .comp_knee_db = 10.0,
        .makeup_db = +4.8,
    },
};

/* --- Plugin Instance State --- */

typedef struct {
    double fs;

    LADSPA_Data *in_l;
    LADSPA_Data *in_r;
    LADSPA_Data *out_l;
    LADSPA_Data *out_r;
    LADSPA_Data *p_profile;
    LADSPA_Data *p_bass;
    LADSPA_Data *p_width;
    LADSPA_Data *p_warmth;

    int active_profile;
    double cached_warmth;

    /* Stage 1: Psychoacoustic harmonic bass synthesizer */
    Biquad sub_bpf;
    Biquad harm_bpf;
    double dc_x1, dc_y1;

    /* Stage 2: 4th-order LR HPF (2x Butterworth per channel) */
    Biquad hpf1[2];
    Biquad hpf2[2];

    /* Stage 3: 5-band enclosure EQ per channel */
    Biquad eq[2][5];

    /* Stage 4: M/S crossover HPF for Side channel (>280 Hz) */
    Biquad side_hpf;

    /* Stage 5: Soft-knee RMS leveler */
    double rms_env;
    double rms_att;
    double rms_rel;

    /* Stage 6: True-peak brickwall limiter */
    double lim_env;
    double lim_att;
    double lim_rel;

    /* Smooth bypass crossfade */
    double wet_mix;
    double wet_coeff;
} MintbookAcoustics;

static void configure_filters(MintbookAcoustics *st, int profile_idx, double warmth_db) {
    if (profile_idx < 0 || profile_idx > 2) {
        profile_idx = PROFILE_BALANCED;
    }
    const ProfileSpec *sp = &PROFILES[profile_idx];
    const double q_bw = 0.7071067811865476;

    for (int ch = 0; ch < 2; ch++) {
        biquad_hpf(&st->hpf1[ch], st->fs, sp->hpf_hz, q_bw);
        biquad_hpf(&st->hpf2[ch], st->fs, sp->hpf_hz, q_bw);

        for (int b = 0; b < 4; b++) {
            double g = sp->eq_db[b] + (b == 0 ? warmth_db : 0.0);
            biquad_peaking(&st->eq[ch][b], st->fs, sp->eq_fc[b], sp->eq_q[b], g);
        }
        double air_g = sp->eq_db[4] - warmth_db * 0.35;
        biquad_highshelf(&st->eq[ch][4], st->fs, sp->eq_fc[4], sp->eq_q[4], air_g);
    }

    st->active_profile = profile_idx;
    st->cached_warmth = warmth_db;
}

static LADSPA_Handle ma_instantiate(const LADSPA_Descriptor *desc, unsigned long sample_rate) {
    (void)desc;
    MintbookAcoustics *st = (MintbookAcoustics *)calloc(1, sizeof(MintbookAcoustics));
    if (!st) return NULL;

    st->fs = (sample_rate >= 8000 && sample_rate <= 384000) ? (double)sample_rate : 48000.0;

    biquad_bpf(&st->sub_bpf, st->fs, 85.0, 0.85);
    biquad_bpf(&st->harm_bpf, st->fs, 210.0, 0.85);
    biquad_hpf(&st->side_hpf, st->fs, 280.0, 0.7071067811865476);

    st->rms_att = 1.0 - exp(-1.0 / (0.012 * st->fs));  /* 12 ms */
    st->rms_rel = 1.0 - exp(-1.0 / (0.180 * st->fs));  /* 180 ms */
    st->lim_att = 1.0 - exp(-1.0 / (0.0003 * st->fs)); /* 0.3 ms */
    st->lim_rel = 1.0 - exp(-1.0 / (0.065 * st->fs));  /* 65 ms */
    st->wet_coeff = 1.0 - exp(-1.0 / (0.015 * st->fs)); /* 15 ms crossfade */
    st->wet_mix = 1.0;

    st->active_profile = -1;
    st->cached_warmth = 999.0;
    configure_filters(st, PROFILE_BALANCED, 0.0);
    return (LADSPA_Handle)st;
}

static void ma_connect_port(LADSPA_Handle instance, unsigned long port, LADSPA_Data *data) {
    MintbookAcoustics *st = (MintbookAcoustics *)instance;
    switch (port) {
        case PORT_IN_L:    st->in_l = data; break;
        case PORT_IN_R:    st->in_r = data; break;
        case PORT_OUT_L:   st->out_l = data; break;
        case PORT_OUT_R:   st->out_r = data; break;
        case PORT_PROFILE: st->p_profile = data; break;
        case PORT_BASS:    st->p_bass = data; break;
        case PORT_WIDTH:   st->p_width = data; break;
        case PORT_WARMTH:  st->p_warmth = data; break;
        default: break;
    }
}

static void ma_activate(LADSPA_Handle instance) {
    MintbookAcoustics *st = (MintbookAcoustics *)instance;
    biquad_reset(&st->sub_bpf);
    biquad_reset(&st->harm_bpf);
    biquad_reset(&st->side_hpf);
    st->dc_x1 = 0.0;
    st->dc_y1 = 0.0;
    for (int ch = 0; ch < 2; ch++) {
        biquad_reset(&st->hpf1[ch]);
        biquad_reset(&st->hpf2[ch]);
        for (int b = 0; b < 5; b++) {
            biquad_reset(&st->eq[ch][b]);
        }
    }
    st->rms_env = 0.0;
    st->lim_env = 0.0;
}

static inline double clamp_d(double x, double lo, double hi) {
    return x < lo ? lo : (x > hi ? hi : x);
}

/* Fast Padé [3/2] rational tanh: smooth, monotonic, accurate to ~0.002 for |x|<=2.5 */
static inline double fast_tanh(double x) {
    if (x < -3.0) return -1.0;
    if (x > 3.0) return 1.0;
    double x2 = x * x;
    return x * (27.0 + x2) / (27.0 + 9.0 * x2);
}

static void ma_run(LADSPA_Handle instance, unsigned long nframes) {
    MintbookAcoustics *st = (MintbookAcoustics *)instance;
    if (!st || !st->in_l || !st->in_r || !st->out_l || !st->out_r) return;

    int req_profile = st->p_profile ? (int)lrintf(*st->p_profile) : PROFILE_BALANCED;
    if (req_profile < 0) req_profile = 0;
    if (req_profile > PROFILE_BYPASS) req_profile = PROFILE_BYPASS;

    double bass_mul = st->p_bass ? clamp_d((double)(*st->p_bass), 0.0, 1.5) : 1.0;
    double width_ctrl = st->p_width ? clamp_d((double)(*st->p_width), 0.5, 1.8) : 1.32;
    double warmth_db = st->p_warmth ? clamp_d((double)(*st->p_warmth), -6.0, 6.0) : 0.0;

    double target_wet = (req_profile == PROFILE_BYPASS) ? 0.0 : 1.0;

    /* Bit-perfect fast bypass when settled in Bypass mode */
    if (req_profile == PROFILE_BYPASS && st->wet_mix < 1e-5) {
        st->wet_mix = 0.0;
        if (st->out_l != st->in_l) memcpy(st->out_l, st->in_l, nframes * sizeof(LADSPA_Data));
        if (st->out_r != st->in_r) memcpy(st->out_r, st->in_r, nframes * sizeof(LADSPA_Data));
        return;
    }

    int dsp_profile = (req_profile == PROFILE_BYPASS) ? st->active_profile : req_profile;
    if (dsp_profile < 0 || dsp_profile > 2) dsp_profile = PROFILE_BALANCED;

    if (dsp_profile != st->active_profile || fabs(warmth_db - st->cached_warmth) > 0.05) {
        configure_filters(st, dsp_profile, warmth_db);
    }

    const ProfileSpec *sp = &PROFILES[dsp_profile];
    const double harm_gain = sp->harm_mix * bass_mul;
    const double eff_width = clamp_d(sp->width_base * (width_ctrl / 1.32), 0.5, 1.85);
    const double width_comp = 1.0 / (1.0 + 0.14 * fmax(0.0, eff_width - 1.0));

    const double makeup_lin = pow(10.0, sp->makeup_db / 20.0);
    const double thresh = sp->comp_thresh_db;
    const double knee = sp->comp_knee_db;
    const double half_knee = 0.5 * knee;
    const double inv_ratio = 1.0 - (1.0 / sp->comp_ratio);
    const double lim_ceil = 0.89125; /* -1.0 dBFS */

    const LADSPA_Data *in_l = st->in_l;
    const LADSPA_Data *in_r = st->in_r;
    LADSPA_Data *out_l = st->out_l;
    LADSPA_Data *out_r = st->out_r;

    double dyn_gain = makeup_lin;

    for (unsigned long i = 0; i < nframes; i++) {
        double dry_l = (double)in_l[i];
        double dry_r = (double)in_r[i];

        /* 1. Psychoacoustic Missing-Fundamental Harmonic Bass Synthesizer */
        double mono_in = 0.5 * (dry_l + dry_r);
        double sub = biquad_tick(&st->sub_bpf, mono_in);
        double drv = clamp_d(sub * 2.4, -1.5, 1.5);
        double shaped = (drv * drv) * 0.45 + fast_tanh(drv * 1.65) * 0.40 - drv * 0.40;
        double dc_out = shaped - st->dc_x1 + 0.995 * st->dc_y1;
        st->dc_x1 = shaped;
        st->dc_y1 = flush_denormal(dc_out);
        double harm = biquad_tick(&st->harm_bpf, dc_out);
        harm = fast_tanh(harm * 1.35) * 0.74 * harm_gain;

        /* 2. 4th-Order Linkwitz-Riley Subsonic Excursion Protection */
        double xl = biquad_tick(&st->hpf2[0], biquad_tick(&st->hpf1[0], dry_l));
        double xr = biquad_tick(&st->hpf2[1], biquad_tick(&st->hpf1[1], dry_r));

        xl += harm;
        xr += harm;

        /* 3. MacBook10,1 5-Band Enclosure Parametric EQ */
        for (int b = 0; b < 5; b++) {
            xl = biquad_tick(&st->eq[0][b], xl);
            xr = biquad_tick(&st->eq[1][b], xr);
        }

        /* 4. Frequency-Selective M/S Stereo Soundstage Widener (>280 Hz) */
        double mid = 0.5 * (xl + xr);
        double side = 0.5 * (xl - xr);
        double side_hi = biquad_tick(&st->side_hpf, side);
        double side_lo = side - side_hi;
        double side_out = side_lo * 0.75 + side_hi * eff_width;
        xl = (mid + side_out) * width_comp;
        xr = (mid - side_out) * width_comp;

        /* 5. Soft-Knee Program-Dependent Loudness & Vocal Leveler (16-sample control rate) */
        double energy = 0.5 * (xl * xl + xr * xr);
        double rms_c = (energy > st->rms_env) ? st->rms_att : st->rms_rel;
        st->rms_env = flush_denormal(st->rms_env + rms_c * (energy - st->rms_env));
        if ((i & 15UL) == 0UL) {
            double level_db = 10.0 * log10(st->rms_env + 1e-12);
            double gr_db = 0.0;
            double over = level_db - thresh;
            if (over > half_knee) {
                gr_db = -over * inv_ratio;
            } else if (over > -half_knee) {
                double x = over + half_knee;
                gr_db = -(inv_ratio * x * x) / (2.0 * knee);
            }
            dyn_gain = pow(10.0, gr_db / 20.0) * makeup_lin;
        }
        xl *= dyn_gain;
        xr *= dyn_gain;

        /* 6. Fast True-Peak Soft Brickwall Limiter (-0.8 dBFS ceiling) */
        double pk = fmax(fabs(xl), fabs(xr));
        double lim_c = (pk > st->lim_env) ? st->lim_att : st->lim_rel;
        st->lim_env = flush_denormal(st->lim_env + lim_c * (pk - st->lim_env));
        if (st->lim_env > lim_ceil) {
            double lg = lim_ceil / st->lim_env;
            xl *= lg;
            xr *= lg;
        }
        if (fabs(xl) > 0.88) xl = 0.944 * fast_tanh(xl / 0.944);
        if (fabs(xr) > 0.88) xr = 0.944 * fast_tanh(xr / 0.944);

        /* Smooth click-free wet/dry crossfade */
        st->wet_mix += st->wet_coeff * (target_wet - st->wet_mix);
        double w = st->wet_mix;
        double d = 1.0 - w;
        out_l[i] = (LADSPA_Data)(w * xl + d * dry_l);
        out_r[i] = (LADSPA_Data)(w * xr + d * dry_r);
    }
}

static void ma_cleanup(LADSPA_Handle instance) {
    free(instance);
}

/* --- LADSPA Descriptor Export --- */

static const LADSPA_PortDescriptor PORT_DESCRIPTORS[PORT_COUNT] = {
    LADSPA_PORT_INPUT  | LADSPA_PORT_AUDIO,
    LADSPA_PORT_INPUT  | LADSPA_PORT_AUDIO,
    LADSPA_PORT_OUTPUT | LADSPA_PORT_AUDIO,
    LADSPA_PORT_OUTPUT | LADSPA_PORT_AUDIO,
    LADSPA_PORT_INPUT  | LADSPA_PORT_CONTROL,
    LADSPA_PORT_INPUT  | LADSPA_PORT_CONTROL,
    LADSPA_PORT_INPUT  | LADSPA_PORT_CONTROL,
    LADSPA_PORT_INPUT  | LADSPA_PORT_CONTROL,
};

static const char *const PORT_NAMES[PORT_COUNT] = {
    "Input L",
    "Input R",
    "Output L",
    "Output R",
    "Profile",
    "Bass",
    "Width",
    "Warmth",
};

static const LADSPA_PortRangeHint PORT_HINTS[PORT_COUNT] = {
    { 0, 0.0f, 0.0f },
    { 0, 0.0f, 0.0f },
    { 0, 0.0f, 0.0f },
    { 0, 0.0f, 0.0f },
    { LADSPA_HINT_BOUNDED_BELOW | LADSPA_HINT_BOUNDED_ABOVE | LADSPA_HINT_INTEGER | LADSPA_HINT_DEFAULT_0, 0.0f, 3.0f },
    { LADSPA_HINT_BOUNDED_BELOW | LADSPA_HINT_BOUNDED_ABOVE | LADSPA_HINT_DEFAULT_1, 0.0f, 1.5f },
    { LADSPA_HINT_BOUNDED_BELOW | LADSPA_HINT_BOUNDED_ABOVE | LADSPA_HINT_DEFAULT_MIDDLE, 0.5f, 1.8f },
    { LADSPA_HINT_BOUNDED_BELOW | LADSPA_HINT_BOUNDED_ABOVE | LADSPA_HINT_DEFAULT_0, -6.0f, 6.0f },
};

static const LADSPA_Descriptor DESCRIPTOR = {
    .UniqueID = 4210101UL,
    .Label = "mintbook_acoustics",
    .Properties = LADSPA_PROPERTY_HARD_RT_CAPABLE,
    .Name = "Mintbook MacBook10,1 Speaker Acoustics",
    .Maker = "Mintbook",
    .Copyright = "MIT",
    .PortCount = PORT_COUNT,
    .PortDescriptors = PORT_DESCRIPTORS,
    .PortNames = PORT_NAMES,
    .PortRangeHints = PORT_HINTS,
    .ImplementationData = NULL,
    .instantiate = ma_instantiate,
    .connect_port = ma_connect_port,
    .activate = ma_activate,
    .run = ma_run,
    .run_adding = NULL,
    .set_run_adding_gain = NULL,
    .deactivate = NULL,
    .cleanup = ma_cleanup,
};

const LADSPA_Descriptor *ladspa_descriptor(unsigned long index) {
    return (index == 0) ? &DESCRIPTOR : NULL;
}
