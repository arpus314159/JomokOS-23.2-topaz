use std::collections::VecDeque;
use std::ffi::{CStr, CString};
use std::fs;
use std::os::raw::{c_char, c_int, c_void};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;

#[repr(C)]
pub struct JNINativeInterface {
    reserved0: *mut c_void,
    reserved1: *mut c_void,
    reserved2: *mut c_void,
    reserved3: *mut c_void,
    get_version: *mut c_void,
    define_class: *mut c_void,
    find_class: *mut c_void,
    from_reflected_method: *mut c_void,
    from_reflected_field: *mut c_void,
    to_reflected_method: *mut c_void,
    get_superclass: *mut c_void,
    is_assignable_from: *mut c_void,
    to_reflected_field: *mut c_void,
    throw: *mut c_void,
    throw_new: *mut c_void,
    exception_occurred: *mut c_void,
    exception_described: *mut c_void,
    exception_clear: *mut c_void,
    fatal_error: *mut c_void,
    push_local_frame: *mut c_void,
    pop_local_frame: *mut c_void,
    new_global_ref: *mut c_void,
    delete_global_ref: *mut c_void,
    delete_local_ref: *mut c_void,
    is_same_object: *mut c_void,
    new_local_ref: *mut c_void,
    ensure_local_capacity: *mut c_void,
    alloc_object: *mut c_void,
    new_object: *mut c_void,
    new_object_v: *mut c_void,
    new_object_a: *mut c_void,
    get_object_class: *mut c_void,
    is_instance_of: *mut c_void,
    get_method_id: *mut c_void,
    call_object_method: *mut c_void,
    call_object_method_v: *mut c_void,
    call_object_method_a: *mut c_void,
    call_boolean_method: *mut c_void,
    call_boolean_method_v: *mut c_void,
    call_boolean_method_a: *mut c_void,
    call_byte_method: *mut c_void,
    call_byte_method_v: *mut c_void,
    call_byte_method_a: *mut c_void,
    call_char_method: *mut c_void,
    call_char_method_v: *mut c_void,
    call_char_method_a: *mut c_void,
    call_short_method: *mut c_void,
    call_short_method_v: *mut c_void,
    call_short_method_a: *mut c_void,
    call_int_method: *mut c_void,
    call_int_method_v: *mut c_void,
    call_int_method_a: *mut c_void,
    call_long_method: *mut c_void,
    call_long_method_v: *mut c_void,
    call_long_method_a: *mut c_void,
    call_float_method: *mut c_void,
    call_float_method_v: *mut c_void,
    call_float_method_a: *mut c_void,
    call_double_method: *mut c_void,
    call_double_method_v: *mut c_void,
    call_double_method_a: *mut c_void,
    call_void_method: *mut c_void,
    call_void_method_v: *mut c_void,
    call_void_method_a: *mut c_void,
    call_nonvirtual_object_method: *mut c_void,
    call_nonvirtual_object_method_v: *mut c_void,
    call_nonvirtual_object_method_a: *mut c_void,
    call_nonvirtual_boolean_method: *mut c_void,
    call_nonvirtual_boolean_method_v: *mut c_void,
    call_nonvirtual_boolean_method_a: *mut c_void,
    call_nonvirtual_byte_method: *mut c_void,
    call_nonvirtual_byte_method_v: *mut c_void,
    call_nonvirtual_byte_method_a: *mut c_void,
    call_nonvirtual_char_method: *mut c_void,
    call_nonvirtual_char_method_v: *mut c_void,
    call_nonvirtual_char_method_a: *mut c_void,
    call_nonvirtual_short_method: *mut c_void,
    call_nonvirtual_short_method_v: *mut c_void,
    call_nonvirtual_short_method_a: *mut c_void,
    call_nonvirtual_int_method: *mut c_void,
    call_nonvirtual_int_method_v: *mut c_void,
    call_nonvirtual_int_method_a: *mut c_void,
    call_nonvirtual_long_method: *mut c_void,
    call_nonvirtual_long_method_v: *mut c_void,
    call_nonvirtual_long_method_a: *mut c_void,
    call_nonvirtual_float_method: *mut c_void,
    call_nonvirtual_float_method_v: *mut c_void,
    call_nonvirtual_float_method_a: *mut c_void,
    call_nonvirtual_double_method: *mut c_void,
    call_nonvirtual_double_method_v: *mut c_void,
    call_nonvirtual_double_method_a: *mut c_void,
    call_nonvirtual_void_method: *mut c_void,
    call_nonvirtual_void_method_v: *mut c_void,
    call_nonvirtual_void_method_a: *mut c_void,
    get_field_id: *mut c_void,
    get_object_field: *mut c_void,
    get_boolean_field: *mut c_void,
    get_byte_field: *mut c_void,
    get_char_field: *mut c_void,
    get_short_field: *mut c_void,
    get_int_field: *mut c_void,
    get_long_field: *mut c_void,
    get_float_field: *mut c_void,
    get_double_field: *mut c_void,
    set_object_field: *mut c_void,
    set_boolean_field: *mut c_void,
    set_byte_field: *mut c_void,
    set_char_field: *mut c_void,
    set_short_field: *mut c_void,
    set_int_field: *mut c_void,
    set_long_field: *mut c_void,
    set_float_field: *mut c_void,
    set_double_field: *mut c_void,
    get_static_method_id: *mut c_void,
    call_static_object_method: *mut c_void,
    call_static_object_method_v: *mut c_void,
    call_static_object_method_a: *mut c_void,
    call_static_boolean_method: *mut c_void,
    call_static_boolean_method_v: *mut c_void,
    call_static_boolean_method_a: *mut c_void,
    call_static_byte_method: *mut c_void,
    call_static_byte_method_v: *mut c_void,
    call_static_byte_method_a: *mut c_void,
    call_static_char_method: *mut c_void,
    call_static_char_method_v: *mut c_void,
    call_static_char_method_a: *mut c_void,
    call_static_short_method: *mut c_void,
    call_static_short_method_v: *mut c_void,
    call_static_short_method_a: *mut c_void,
    call_static_int_method: *mut c_void,
    call_static_int_method_v: *mut c_void,
    call_static_int_method_a: *mut c_void,
    call_static_long_method: *mut c_void,
    call_static_long_method_v: *mut c_void,
    call_static_long_method_a: *mut c_void,
    call_static_float_method: *mut c_void,
    call_static_float_method_v: *mut c_void,
    call_static_float_method_a: *mut c_void,
    call_static_double_method: *mut c_void,
    call_static_double_method_v: *mut c_void,
    call_static_double_method_a: *mut c_void,
    call_static_void_method: *mut c_void,
    call_static_void_method_v: *mut c_void,
    call_static_void_method_a: *mut c_void,
    get_static_field_id: *mut c_void,
    get_static_object_field: *mut c_void,
    get_static_boolean_field: *mut c_void,
    get_static_byte_field: *mut c_void,
    get_static_char_field: *mut c_void,
    get_static_short_field: *mut c_void,
    get_static_int_field: *mut c_void,
    get_static_long_field: *mut c_void,
    get_static_float_field: *mut c_void,
    get_static_double_field: *mut c_void,
    set_static_object_field: *mut c_void,
    set_static_boolean_field: *mut c_void,
    set_static_byte_field: *mut c_void,
    set_static_char_field: *mut c_void,
    set_static_short_field: *mut c_void,
    set_static_int_field: *mut c_void,
    set_static_long_field: *mut c_void,
    set_static_float_field: *mut c_void,
    set_static_double_field: *mut c_void,
    new_string: *mut c_void,
    get_string_length: *mut c_void,
    get_string_chars: *mut c_void,
    release_string_chars: *mut c_void,
    new_string_utf: unsafe extern "C" fn(*mut *const JNINativeInterface, *const c_char) -> *mut c_void,
    get_string_utf_length: *mut c_void,
    get_string_utf_chars: unsafe extern "C" fn(*mut *const JNINativeInterface, *mut c_void, *mut u8) -> *const c_char,
    release_string_utf_chars: unsafe extern "C" fn(*mut *const JNINativeInterface, *mut c_void, *const c_char),
    get_array_length: *mut c_void,
    new_object_array: *mut c_void,
    get_object_array_element: *mut c_void,
    set_object_array_element: *mut c_void,
    new_boolean_array: *mut c_void,
    new_byte_array: *mut c_void,
    new_char_array: *mut c_void,
    new_short_array: *mut c_void,
    new_int_array: unsafe extern "C" fn(*mut *const JNINativeInterface, c_int) -> *mut c_void,
    new_long_array: *mut c_void,
    new_float_array: unsafe extern "C" fn(*mut *const JNINativeInterface, c_int) -> *mut c_void,
    new_double_array: *mut c_void,
    get_boolean_array_elements: *mut c_void,
    get_byte_array_elements: *mut c_void,
    get_char_array_elements: *mut c_void,
    get_short_array_elements: *mut c_void,
    get_int_array_elements: *mut c_void,
    get_long_array_elements: *mut c_void,
    get_float_array_elements: *mut c_void,
    get_double_array_elements: *mut c_void,
    release_boolean_array_elements: *mut c_void,
    release_byte_array_elements: *mut c_void,
    release_char_array_elements: *mut c_void,
    release_short_array_elements: *mut c_void,
    release_int_array_elements: *mut c_void,
    release_long_array_elements: *mut c_void,
    release_float_array_elements: *mut c_void,
    release_double_array_elements: *mut c_void,
    get_boolean_array_region: *mut c_void,
    get_byte_array_region: *mut c_void,
    get_char_array_region: *mut c_void,
    get_short_array_region: *mut c_void,
    get_int_array_region: *mut c_void,
    get_long_array_region: *mut c_void,
    get_float_array_region: *mut c_void,
    get_double_array_region: *mut c_void,
    set_boolean_array_region: *mut c_void,
    set_byte_array_region: *mut c_void,
    set_char_array_region: *mut c_void,
    set_short_array_region: *mut c_void,
    set_int_array_region: unsafe extern "C" fn(*mut *const JNINativeInterface, *mut c_void, c_int, c_int, *const c_int),
    set_long_array_region: *mut c_void,
    set_float_array_region: unsafe extern "C" fn(*mut *const JNINativeInterface, *mut c_void, c_int, c_int, *const f32),
}

type JNIEnv = *mut *const JNINativeInterface;
type JClass = *mut c_void;
type JString = *mut c_void;
type JIntArray = *mut c_void;
type JFloatArray = *mut c_void;

static PREV_CPU_TOTAL: AtomicU64 = AtomicU64::new(0);
static PREV_CPU_IDLE: AtomicU64 = AtomicU64::new(0);
static FPS_HISTORY: Mutex<VecDeque<f32>> = Mutex::new(VecDeque::new());

unsafe fn to_jstring(env: JNIEnv, s: &str) -> JString {
    let cs = CString::new(s).unwrap_or_else(|_| CString::new("").unwrap());
    ((**env).new_string_utf)(env, cs.as_ptr())
}

fn read_int_file(path: &str) -> Option<i64> {
    fs::read_to_string(path).ok()?.trim().parse::<i64>().ok()
}

fn read_cpu_pct() -> i32 {
    let Ok(stat) = fs::read_to_string("/proc/stat") else {
        return -1;
    };
    let Some(first) = stat.lines().next() else {
        return -1;
    };
    let nums: Vec<u64> = first
        .split_whitespace()
        .skip(1)
        .filter_map(|s| s.parse::<u64>().ok())
        .collect();
    if nums.len() < 4 {
        return -1;
    }
    let idle = nums[3].saturating_add(nums.get(4).copied().unwrap_or(0));
    let total: u64 = nums.iter().copied().sum();
    let prev_total = PREV_CPU_TOTAL.swap(total, Ordering::Relaxed);
    let prev_idle = PREV_CPU_IDLE.swap(idle, Ordering::Relaxed);
    if prev_total == 0 || total <= prev_total {
        return -1;
    }
    let dt = total - prev_total;
    let di = idle.saturating_sub(prev_idle);
    let busy = dt.saturating_sub(di);
    ((busy.saturating_mul(100)) / dt).min(100) as i32
}

fn read_mem_avail_mb() -> i32 {
    let Ok(mem) = fs::read_to_string("/proc/meminfo") else {
        return -1;
    };
    for line in mem.lines() {
        if let Some(rest) = line.strip_prefix("MemAvailable:") {
            if let Some(kb) = rest.split_whitespace().next().and_then(|v| v.parse::<i64>().ok()) {
                return (kb / 1024) as i32;
            }
        }
    }
    -1
}

fn read_temp_deci_c() -> i32 {
    if let Some(t) = read_int_file("/sys/class/power_supply/battery/temp") {
        if (0..1200).contains(&t) {
            return t as i32;
        }
    }
    if let Ok(entries) = fs::read_dir("/sys/class/thermal") {
        let mut max_deci = -1i32;
        for entry in entries.flatten() {
            let p = entry.path().join("temp");
            if let Some(raw) = fs::read_to_string(p).ok().and_then(|s| s.trim().parse::<i64>().ok()) {
                let deci = if raw > 1000 { (raw / 100) as i32 } else if raw > 120 { raw as i32 } else { (raw * 10) as i32 };
                if (100..=1100).contains(&deci) && deci > max_deci {
                    max_deci = deci;
                }
            }
        }
        if max_deci > 0 {
            return max_deci;
        }
    }
    -1
}

#[no_mangle]
pub unsafe extern "C" fn Java_org_jomokos_gamespace_NativeEngine_nativeBanner(
    env: JNIEnv,
    _cls: JClass,
) -> JString {
    to_jstring(env, "JomokGameSpace Rust Engine (aarch64)")
}

#[no_mangle]
pub unsafe extern "C" fn Java_org_jomokos_gamespace_NativeEngine_nativeResetFps(
    _env: JNIEnv,
    _cls: JClass,
) {
    if let Ok(mut guard) = FPS_HISTORY.lock() {
        guard.clear();
    }
}

#[no_mangle]
pub unsafe extern "C" fn Java_org_jomokos_gamespace_NativeEngine_nativePushFpsSample(
    env: JNIEnv,
    _cls: JClass,
    sample: f32,
) -> JFloatArray {
    let valid = if sample.is_finite() && (0.0..=240.0).contains(&sample) {
        sample
    } else {
        0.0
    };
    let mut vals = [valid, valid, valid];
    if let Ok(mut guard) = FPS_HISTORY.lock() {
        if guard.len() >= 30 {
            guard.pop_front();
        }
        if valid > 0.5 {
            guard.push_back(valid);
        }
        if !guard.is_empty() {
            let sum: f32 = guard.iter().copied().sum();
            let avg = sum / (guard.len() as f32);
            let mut sorted: Vec<f32> = guard.iter().copied().collect();
            sorted.sort_by(|a, b| a.total_cmp(b));
            let low = sorted[0];
            vals = [valid, avg, low];
        }
    }
    let arr = ((**env).new_float_array)(env, 3);
    if !arr.is_null() {
        ((**env).set_float_array_region)(env, arr, 0, 3, vals.as_ptr());
    }
    arr
}

#[no_mangle]
pub unsafe extern "C" fn Java_org_jomokos_gamespace_NativeEngine_nativeReadTelemetry(
    env: JNIEnv,
    _cls: JClass,
) -> JIntArray {
    let cpu = read_cpu_pct();
    let temp = read_temp_deci_c();
    let mem = read_mem_avail_mb();
    let gpu_mhz = read_int_file("/sys/class/kgsl/kgsl-3d0/gpuclk")
        .map(|hz| (hz / 1_000_000) as i32)
        .unwrap_or(-1);
    let gpu_busy = fs::read_to_string("/sys/class/kgsl/kgsl-3d0/gpu_busy_percentage")
        .ok()
        .and_then(|s| s.trim().trim_end_matches('%').trim().parse::<i32>().ok())
        .unwrap_or(-1);

    let data = [cpu, temp, mem, gpu_mhz, gpu_busy];
    let arr = ((**env).new_int_array)(env, 5);
    if !arr.is_null() {
        ((**env).set_int_array_region)(env, arr, 0, 5, data.as_ptr());
    }
    arr
}

#[no_mangle]
pub unsafe extern "C" fn Java_org_jomokos_gamespace_NativeEngine_nativeDetectGameEngine(
    env: JNIEnv,
    _cls: JClass,
    lib_dir: JString,
) -> JString {
    if lib_dir.is_null() {
        return to_jstring(env, "");
    }
    let ptr = ((**env).get_string_utf_chars)(env, lib_dir, std::ptr::null_mut());
    if ptr.is_null() {
        return to_jstring(env, "");
    }
    let path_str = CStr::from_ptr(ptr).to_string_lossy().into_owned();
    ((**env).release_string_utf_chars)(env, lib_dir, ptr);

    let mut detected = "";
    if let Ok(entries) = fs::read_dir(&path_str) {
        for entry in entries.flatten() {
            let name = entry.file_name();
            let lower = name.to_string_lossy().to_ascii_lowercase();
            if lower == "libunity.so" || lower == "libil2cpp.so" {
                detected = "Unity";
                break;
            } else if lower == "libue4.so" || lower == "libunreal.so" {
                detected = "Unreal";
                break;
            } else if lower == "libgodot_android.so" {
                detected = "Godot";
                break;
            } else if lower.contains("cocos2d") {
                detected = "Cocos";
                break;
            } else if lower == "libgdx.so" {
                detected = "LibGDX";
                break;
            } else if lower.contains("dolphin") || lower.contains("ppsspp") || lower.contains("citra") || lower.contains("yuzu") || lower.contains("retroarch") {
                detected = "Emulator";
                break;
            } else if lower == "libcryengine.so" {
                detected = "CryEngine";
                break;
            }
        }
    }
    to_jstring(env, detected)
}
