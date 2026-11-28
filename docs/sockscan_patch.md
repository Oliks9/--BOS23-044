# Патч sockscan

В 2.28.2 плагин падает: `AttributeError: 'NoneType' object has no attribute 'socket'`.

В `.../plugins/linux/sockscan.py` перед `socket = socket_alloc.socket` добавлено:

```python
if not socket_alloc:
    vollog.log(
        constants.LOGLEVEL_VVV,
        f"Skipping file at {hex(needle_addr)} as socket_alloc container_of is invalid",
    )
    return None
```

Готовый патч: `patches/sockscan-2.28.2-none-check.patch`.
