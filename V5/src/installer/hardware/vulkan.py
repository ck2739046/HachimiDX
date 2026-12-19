"""在独立子进程中枚举 Vulkan 集显和独显，检查是否存在可用计算队列。"""

import ctypes

from .probe_types import Device

_MAX_ENUMERATION_ATTEMPTS = 3

VK_SUCCESS = 0
VK_INCOMPLETE = 5
VK_STRUCTURE_TYPE_APPLICATION_INFO = 0
VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO = 1
VK_QUEUE_COMPUTE_BIT = 0x00000002
VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU = 1
VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU = 2
VK_MAX_PHYSICAL_DEVICE_NAME_SIZE = 256
LOAD_LIBRARY_SEARCH_SYSTEM32 = 0x00000800


VkInstance = ctypes.c_void_p
VkPhysicalDevice = ctypes.c_void_p
VkResult = ctypes.c_int32


class _VkApplicationInfo(ctypes.Structure):
    _fields_ = [
        ("sType", ctypes.c_uint32),
        ("pNext", ctypes.c_void_p),
        ("pApplicationName", ctypes.c_char_p),
        ("applicationVersion", ctypes.c_uint32),
        ("pEngineName", ctypes.c_char_p),
        ("engineVersion", ctypes.c_uint32),
        ("apiVersion", ctypes.c_uint32),
    ]


class _VkInstanceCreateInfo(ctypes.Structure):
    _fields_ = [
        ("sType", ctypes.c_uint32),
        ("pNext", ctypes.c_void_p),
        ("flags", ctypes.c_uint32),
        ("pApplicationInfo", ctypes.POINTER(_VkApplicationInfo)),
        ("enabledLayerCount", ctypes.c_uint32),
        ("ppEnabledLayerNames", ctypes.c_void_p),
        ("enabledExtensionCount", ctypes.c_uint32),
        ("ppEnabledExtensionNames", ctypes.c_void_p),
    ]


class _VkPhysicalDeviceProperties(ctypes.Structure):
    _fields_ = [
        ("_header", ctypes.c_uint32 * 4),
        ("deviceType", ctypes.c_uint32),
        ("deviceName", ctypes.c_char * VK_MAX_PHYSICAL_DEVICE_NAME_SIZE),
        # 按 vulkan_core.h 的 Windows x64 布局保留未读取的字段。
        # UUID 结束于偏移 292，limits 按 8 字节对齐，从 296 开始占 504 字节。
        ("pipelineCacheUUID", ctypes.c_uint8 * 16),
        ("limits", ctypes.c_uint64 * 63),
        ("sparseProperties", ctypes.c_uint32 * 5),
    ]


class _VkExtent3D(ctypes.Structure):
    _fields_ = [
        ("width", ctypes.c_uint32),
        ("height", ctypes.c_uint32),
        ("depth", ctypes.c_uint32),
    ]


class _VkQueueFamilyProperties(ctypes.Structure):
    _fields_ = [
        ("queueFlags", ctypes.c_uint32),
        ("queueCount", ctypes.c_uint32),
        ("timestampValidBits", ctypes.c_uint32),
        ("minImageTransferGranularity", _VkExtent3D),
    ]


def _make_version(major: int, minor: int, patch: int) -> int:
    # Vulkan 1.0 的 VK_MAKE_VERSION 将三段版本号打包到同一个 32 位整数。
    return (major << 22) | (minor << 12) | patch


def _configure_vulkan_functions(vulkan) -> None:
    vulkan.vkCreateInstance.argtypes = [
        ctypes.POINTER(_VkInstanceCreateInfo),
        ctypes.c_void_p,
        ctypes.POINTER(VkInstance),
    ]
    vulkan.vkCreateInstance.restype = VkResult

    vulkan.vkDestroyInstance.argtypes = [VkInstance, ctypes.c_void_p]
    vulkan.vkDestroyInstance.restype = None

    vulkan.vkEnumeratePhysicalDevices.argtypes = [
        VkInstance,
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(VkPhysicalDevice),
    ]
    vulkan.vkEnumeratePhysicalDevices.restype = VkResult

    vulkan.vkGetPhysicalDeviceProperties.argtypes = [
        VkPhysicalDevice,
        ctypes.POINTER(_VkPhysicalDeviceProperties),
    ]
    vulkan.vkGetPhysicalDeviceProperties.restype = None

    vulkan.vkGetPhysicalDeviceQueueFamilyProperties.argtypes = [
        VkPhysicalDevice,
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(_VkQueueFamilyProperties),
    ]
    vulkan.vkGetPhysicalDeviceQueueFamilyProperties.restype = None


def _create_instance(vulkan) -> VkInstance:
    app_info = _VkApplicationInfo(
        sType=VK_STRUCTURE_TYPE_APPLICATION_INFO,
        pNext=None,
        pApplicationName=b"HachimiDX Installer",
        applicationVersion=_make_version(1, 0, 0),
        pEngineName=None,
        engineVersion=0,
        apiVersion=_make_version(1, 0, 0),
    )
    create_info = _VkInstanceCreateInfo(
        sType=VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,
        pNext=None,
        flags=0,
        pApplicationInfo=ctypes.pointer(app_info),
        enabledLayerCount=0,
        ppEnabledLayerNames=None,
        enabledExtensionCount=0,
        ppEnabledExtensionNames=None,
    )
    instance = VkInstance()
    result = vulkan.vkCreateInstance(
        ctypes.byref(create_info), None, ctypes.byref(instance)
    )
    if result != VK_SUCCESS or not instance:
        raise RuntimeError(f"vkCreateInstance failed with VkResult {result}")
    return instance


def _enumerate_physical_devices(vulkan, instance: VkInstance) -> list[VkPhysicalDevice]:
    # 第一次调用查询数量，第二次才填充数组。两次调用之间显卡列表可能变化。
    for _ in range(_MAX_ENUMERATION_ATTEMPTS):
        count = ctypes.c_uint32(0)
        result = vulkan.vkEnumeratePhysicalDevices(instance, ctypes.byref(count), None)
        if result != VK_SUCCESS:
            raise RuntimeError(
                f"vkEnumeratePhysicalDevices(count) failed with VkResult {result}"
            )
        if count.value == 0:
            return []

        devices = (VkPhysicalDevice * count.value)()
        actual_count = ctypes.c_uint32(count.value)
        result = vulkan.vkEnumeratePhysicalDevices(
            instance, ctypes.byref(actual_count), devices
        )
        if result == VK_SUCCESS:
            return list(devices[: actual_count.value])
        # VK_INCOMPLETE 表示数组容量不够，重新查询数量再分配。
        if result != VK_INCOMPLETE:
            raise RuntimeError(
                f"vkEnumeratePhysicalDevices(list) failed with VkResult {result}"
            )

    raise RuntimeError("Vulkan physical device list kept changing during enumeration")


def _has_compute_queue(vulkan, device: VkPhysicalDevice) -> bool:
    count = ctypes.c_uint32(0)
    vulkan.vkGetPhysicalDeviceQueueFamilyProperties(device, ctypes.byref(count), None)
    if count.value == 0:
        return False

    properties = (_VkQueueFamilyProperties * count.value)()
    vulkan.vkGetPhysicalDeviceQueueFamilyProperties(
        device, ctypes.byref(count), properties
    )
    # 只有标记支持计算、且至少有一条队列的队列族才可用于 NCNN。
    for queue_family in properties[: count.value]:
        if queue_family.queueCount == 0:
            continue
        if queue_family.queueFlags & VK_QUEUE_COMPUTE_BIT:
            return True
    return False


def enumerate_devices() -> list[Device]:
    vulkan = ctypes.WinDLL("vulkan-1.dll", winmode=LOAD_LIBRARY_SEARCH_SYSTEM32)
    _configure_vulkan_functions(vulkan)
    instance = _create_instance(vulkan)
    try:
        devices = _enumerate_physical_devices(vulkan, instance)

        gpus = []
        for device in devices:
            properties = _VkPhysicalDeviceProperties()
            vulkan.vkGetPhysicalDeviceProperties(device, ctypes.byref(properties))

            if properties.deviceType not in {
                VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU,
                VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU,
            }:
                continue
            name_bytes = bytes(properties.deviceName).split(b"\0", 1)[0]
            gpu_name = name_bytes.decode("utf-8", errors="replace")
            has_compute_queue = _has_compute_queue(vulkan, device)
            gpus.append(Device(name=gpu_name, supported=has_compute_queue))
        return gpus
    finally:
        vulkan.vkDestroyInstance(instance, None)
