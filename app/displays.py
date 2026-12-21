"""Translate Qt monitor selections before PsychoPy can fall back to screen 0."""


def _screens():
    # Same default display as PsychoPy's pyglet backend. Keep GUI imports lazy
    # so a command-line plan or a mock experiment needs no display connection.
    try:
        from pyglet.canvas import get_display
    except ImportError:
        from pyglet.display import get_display
    return get_display().get_screens()


def _device_key(name):
    # Windows reports either DISPLAY2 or \\.\DISPLAY2. Match the entire name,
    # since the suffix identifies the device and is not its enumeration index.
    value = name.strip().casefold()
    return value[4:] if value.startswith("\\\\.\\") else value


def psychopy_screen(index: int, name: str = "") -> int:
    """Resolve a Qt device name or validate an explicit zero-based pyglet index."""
    if type(index) is not int or index < 0:
        raise ValueError("被试屏幕序号必须是从 0 开始的整数。")
    if not isinstance(name, str):
        raise ValueError("被试屏幕名称无效，请重新选择。")
    screens = _screens()
    if not screens:
        raise ValueError("PsychoPy 未找到可用屏幕。请检查显示器连接并重启控制台。")
    if not name:
        if index >= len(screens):
            raise ValueError(f"被试屏幕序号 {index} 不可用。PsychoPy 当前可用序号为 0 至 {len(screens)-1}。")
        return index

    requested = _device_key(name)
    matches = []
    available = []
    for i, screen in enumerate(screens):
        # pyglet 1.4.11 Win32Screen uses GetMonitorInfoW to read szDevice.
        get_name = getattr(screen, "get_device_name", None)
        try:
            device = get_name() if get_name else ""
        except OSError:
            device = ""
        available.append(device if isinstance(device, str) and device else "名称未知")
        if requested and isinstance(device, str) and _device_key(device) == requested:
            matches.append(i)
    if len(matches) != 1:
        raise ValueError(f"无法唯一匹配被试屏幕 {name}。PsychoPy 检测到 {'、'.join(available)}。"
                         "请检查显示器连接和 Windows 扩展显示设置，重启控制台并重新选择被试屏幕。")
    return matches[0]
