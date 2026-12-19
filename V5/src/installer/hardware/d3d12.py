"""通过 DXGI 枚举硬件适配器，逐个测试 Direct3D 12 功能级别 12_0。"""

import ctypes
import uuid
from collections.abc import Callable
from ctypes import wintypes

from .probe_types import Device

D3D_FEATURE_LEVEL_12_0 = 0xC000
DXGI_ADAPTER_FLAG_SOFTWARE = 0x00000002
DXGI_ERROR_NOT_FOUND = 0x887A0002
LOAD_LIBRARY_SEARCH_SYSTEM32 = 0x00000800

HRESULT = ctypes.c_long

# Windows SDK 中的 COM 虚表槽位，包含继承自父接口的方法，索引从 0 开始。
_IUNKNOWN_RELEASE = 2
_IDXGI_ADAPTER1_GET_DESC1 = 10
_IDXGI_FACTORY1_ENUM_ADAPTERS1 = 12


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _DXGI_ADAPTER_DESC1(ctypes.Structure):
    _fields_ = [
        ("Description", wintypes.WCHAR * 128),
        ("_unused_ids", wintypes.UINT * 4),
        ("_unused_memory", ctypes.c_size_t * 3),
        ("_unused_luid", ctypes.c_byte * 8),
        ("Flags", wintypes.UINT),
    ]


IID_IDXGIFactory1 = _GUID.from_buffer_copy(
    uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le
)
IID_ID3D12Device = _GUID.from_buffer_copy(
    uuid.UUID("189819f1-1db6-4b57-be54-1821339b85f7").bytes_le
)


def _hresult_code(result: int) -> int:
    # HRESULT 以有符号整数返回，比较 DXGI 十六进制常量时按无符号值解释。
    return ctypes.c_uint32(result).value


def _failed(result: int) -> bool:
    return result < 0


def _get_com_method(instance, index: int, restype, *argtypes) -> Callable:
    # COM 对象的首个指针指向虚表。用接口声明的参数类型包装方法地址。
    vtable = ctypes.cast(
        instance,
        ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)),
    ).contents
    method_address = vtable[index]
    if not method_address:
        raise RuntimeError(f"COM vtable method {index} is unavailable")
    prototype = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    return prototype(method_address)


def _release_com_object(instance: ctypes.c_void_p) -> None:
    if not instance:
        return
    release = _get_com_method(instance, _IUNKNOWN_RELEASE, wintypes.ULONG)
    release(instance)
    instance.value = None


def _configure_functions(dxgi, d3d12) -> None:
    dxgi.CreateDXGIFactory1.argtypes = [
        ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    dxgi.CreateDXGIFactory1.restype = HRESULT

    d3d12.D3D12CreateDevice.argtypes = [
        ctypes.c_void_p,
        wintypes.UINT,
        ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    d3d12.D3D12CreateDevice.restype = HRESULT


def _create_dxgi_factory(dxgi) -> ctypes.c_void_p:
    factory = ctypes.c_void_p()
    result = dxgi.CreateDXGIFactory1(
        ctypes.byref(IID_IDXGIFactory1),
        ctypes.byref(factory),
    )
    if _failed(result) or not factory:
        raise RuntimeError(
            f"CreateDXGIFactory1 failed with HRESULT 0x{_hresult_code(result):08X}"
        )
    return factory


def _get_adapter_desc(adapter: ctypes.c_void_p) -> _DXGI_ADAPTER_DESC1:
    get_desc1 = _get_com_method(
        adapter,
        _IDXGI_ADAPTER1_GET_DESC1,
        HRESULT,
        ctypes.POINTER(_DXGI_ADAPTER_DESC1),
    )
    desc = _DXGI_ADAPTER_DESC1()
    result = get_desc1(adapter, ctypes.byref(desc))
    if _failed(result):
        raise RuntimeError(
            f"IDXGIAdapter1::GetDesc1 failed with HRESULT 0x{_hresult_code(result):08X}"
        )
    return desc


def _supports_d3d12(d3d12, adapter: ctypes.c_void_p) -> bool:
    # 输出指针传空时只检查支持情况。成功可返回 S_FALSE (1)，不能只判断等于 0。
    result = d3d12.D3D12CreateDevice(
        adapter,
        D3D_FEATURE_LEVEL_12_0,
        ctypes.byref(IID_ID3D12Device),
        None,
    )
    return not _failed(result)


def _enumerate_d3d12_gpus(dxgi, d3d12) -> list[Device]:
    factory = _create_dxgi_factory(dxgi)
    try:
        enum_adapters1 = _get_com_method(
            factory,
            _IDXGI_FACTORY1_ENUM_ADAPTERS1,
            HRESULT,
            wintypes.UINT,
            ctypes.POINTER(ctypes.c_void_p),
        )
        gpus = []
        index = 0

        while True:
            adapter = ctypes.c_void_p()
            result = enum_adapters1(factory, index, ctypes.byref(adapter))
            # NOT_FOUND 是正常的枚举结束标志，第一项就返回它表示没有适配器。
            if _hresult_code(result) == DXGI_ERROR_NOT_FOUND:
                break
            if _failed(result) or not adapter:
                raise RuntimeError(
                    f"IDXGIFactory1::EnumAdapters1 failed at index {index} "
                    f"with HRESULT 0x{_hresult_code(result):08X}"
                )

            index += 1
            try:
                desc = _get_adapter_desc(adapter)
                if desc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE:
                    continue

                gpu_name = desc.Description.rstrip("\0")
                supported = _supports_d3d12(d3d12, adapter)
                gpus.append(Device(name=gpu_name, supported=supported))
            finally:
                # 即使跳过软件适配器，也要归还本次枚举取得的引用。
                _release_com_object(adapter)

        return gpus
    finally:
        _release_com_object(factory)


def enumerate_devices() -> list[Device]:
    dxgi = ctypes.WinDLL("dxgi.dll", winmode=LOAD_LIBRARY_SEARCH_SYSTEM32)
    d3d12 = ctypes.WinDLL("d3d12.dll", winmode=LOAD_LIBRARY_SEARCH_SYSTEM32)
    _configure_functions(dxgi, d3d12)
    return _enumerate_d3d12_gpus(dxgi, d3d12)
