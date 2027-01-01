# === JomokOS Snapdragon 685 (SM6225-AD) Kernel, GPU 1260MHz Overclock & WALT Tuning ===
SILVER_MAX=$(cat /sys/devices/system/cpu/cpufreq/policy0/scaling_max_freq 2>/dev/null || echo 1900800)
GOLD_MAX=$(cat /sys/devices/system/cpu/cpufreq/policy4/scaling_max_freq 2>/dev/null || echo 2803200)

if [ -d /sys/devices/system/cpu/cpufreq/policy0/walt ]; then
    echo "$SILVER_MAX" > /sys/devices/system/cpu/cpufreq/policy0/walt/hispeed_freq
    echo 75 > /sys/devices/system/cpu/cpufreq/policy0/walt/hispeed_load 2>/dev/null || true
    echo 500 > /sys/devices/system/cpu/cpufreq/policy0/walt/up_rate_limit_us 2>/dev/null || true
    echo 0 > /sys/devices/system/cpu/cpufreq/policy0/walt/pl 2>/dev/null || true
fi

if [ -d /sys/devices/system/cpu/cpufreq/policy4/walt ]; then
    echo "$GOLD_MAX" > /sys/devices/system/cpu/cpufreq/policy4/walt/hispeed_freq
    echo 75 > /sys/devices/system/cpu/cpufreq/policy4/walt/hispeed_load 2>/dev/null || true
    echo 500 > /sys/devices/system/cpu/cpufreq/policy4/walt/up_rate_limit_us 2>/dev/null || true
    echo 1 > /sys/devices/system/cpu/cpufreq/policy4/walt/pl 2>/dev/null || true
fi

if [ -d /sys/devices/system/cpu/cpu4/core_ctl ]; then
    echo 2 > /sys/devices/system/cpu/cpu4/core_ctl/min_cpus
    echo 35 > /sys/devices/system/cpu/cpu4/core_ctl/busy_up_thres
    echo 20 > /sys/devices/system/cpu/cpu4/core_ctl/busy_down_thres
    echo 600 > /sys/devices/system/cpu/cpu4/core_ctl/offline_delay_ms
    echo 2 > /sys/devices/system/cpu/cpu4/core_ctl/task_thres
fi

if [ -d /proc/sys/walt ]; then
    echo 58 > /proc/sys/walt/sched_upmigrate
    echo 42 > /proc/sys/walt/sched_downmigrate
    echo 80 > /proc/sys/walt/sched_group_upmigrate
    echo 60 > /proc/sys/walt/sched_group_downmigrate
    echo 200 > /proc/sys/walt/walt_low_latency_task_threshold
fi

if [ -d /proc/sys/walt/input_boost ]; then
    echo "1516800 0 0 0 1766400 0 0 0" > /proc/sys/walt/input_boost/input_boost_freq
    echo 160 > /proc/sys/walt/input_boost/input_boost_ms
fi

if [ -d /dev/cpuset/foreground/boost ]; then
    echo 0-7 > /dev/cpuset/foreground/boost/cpus
fi

# Adreno 610 Overclock Unlock (up to 1260 MHz when available from DTB/gpucc)
if [ -d /sys/class/kgsl/kgsl-3d0 ]; then
    GPU_MAX=$(cat /sys/class/kgsl/kgsl-3d0/gpu_available_frequencies 2>/dev/null | tr ' ' '\n' | sort -nr | head -n1)
    [ -f /sys/class/kgsl/kgsl-3d0/min_pwrlevel ] && echo 0 > /sys/class/kgsl/kgsl-3d0/min_pwrlevel
    [ -f /sys/class/kgsl/kgsl-3d0/thermal_pwrlevel ] && echo 0 > /sys/class/kgsl/kgsl-3d0/thermal_pwrlevel
    if [ -n "$GPU_MAX" ] && [ -f /sys/class/kgsl/kgsl-3d0/max_gpuclk ]; then
        echo "$GPU_MAX" > /sys/class/kgsl/kgsl-3d0/max_gpuclk
        [ -f /sys/class/kgsl/kgsl-3d0/devfreq/max_freq ] && echo "$GPU_MAX" > /sys/class/kgsl/kgsl-3d0/devfreq/max_freq
    fi
    [ -f /sys/class/kgsl/kgsl-3d0/bus_split ] && echo 0 > /sys/class/kgsl/kgsl-3d0/bus_split
    [ -f /sys/class/kgsl/kgsl-3d0/idle_timer ] && echo 100 > /sys/class/kgsl/kgsl-3d0/idle_timer
fi

# DDR & LLCC/L3 bus-dcvs fast scaling
for ddrbw in /sys/devices/system/cpu/bus_dcvs/DDR/*bwmon-ddr /sys/devices/system/cpu/bus_dcvs/LLCC/*bwmon* /sys/devices/system/cpu/bus_dcvs/L3/*bwmon*; do
    [ -d "$ddrbw" ] || continue
    [ -f "$ddrbw/up_scale" ] && echo 350 > "$ddrbw/up_scale" 2>/dev/null || true
    [ -f "$ddrbw/down_thres" ] && echo 70 > "$ddrbw/down_thres" 2>/dev/null || true
    [ -f "$ddrbw/idle_mbps" ] && echo 2000 > "$ddrbw/idle_mbps" 2>/dev/null || true
    if [ -f "$ddrbw/hw_max_freq" ] && [ -f "$ddrbw/max_freq" ]; then
        cat "$ddrbw/hw_max_freq" > "$ddrbw/max_freq" 2>/dev/null || true
    elif [ -f "$ddrbw/max_freq" ]; then
        echo 2092000 > "$ddrbw/max_freq" 2>/dev/null || true
    fi
done

# Low-latency zRAM & UFS 2.2 random I/O tuning
echo 0 > /proc/sys/vm/page-cluster
echo 100 > /proc/sys/vm/swappiness
echo 70 > /proc/sys/vm/vfs_cache_pressure
echo 5 > /proc/sys/vm/dirty_background_ratio
echo 15 > /proc/sys/vm/dirty_ratio

for q in /sys/block/sd*/queue /sys/block/dm-*/queue; do
    [ -f "$q/read_ahead_kb" ] && echo 128 > "$q/read_ahead_kb"
    [ -f "$q/iostats" ] && echo 0 > "$q/iostats"
done

echo "0 0 0 0" > /proc/sys/kernel/printk
# === End JomokOS Overclock & Performance Tuning ===
