# Патч sockscan

В 2.28.2 плагин падает: `AttributeError: 'NoneType' object has no attribute 'socket'`.

В `.../plugins/linux/sockscan.py` перед `socket = socket_alloc.socket` добавить:

```
if not socket_alloc:
    return None
```
