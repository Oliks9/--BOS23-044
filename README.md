# ЛР38. Захват памяти

Курсовая по безопасности ОС, группа КС-23-18.
Стенд: ALT Server 11.1 (host-3) и ALT Workstation 11.1 (host-4), ядро 6.12.74.

## Скрипты

- `artifact.py` — маркер в странице или TCP-соединении;
- `ladder.py` — 16 групп по 20 с, освобождение блоков, захват AVML;
- `analyze.py` — поиск маркеров по тегу;
- `sink.py`, `receiver.py` — приёмник TCP;
- `capture.py`, `capture_5min_open.py` — основная серия и контрольный прогон.

Маркер: `L38<тег><PROC|NET><номер>:<часть>:<12 hex>`.

## Запуск

```
python3 ladder.py --span 300 --step 20 --mode blocks --tag a002 \
  --remote user@192.168.38.4:/mnt/data/v2_repeats
```

## Результаты

- sockstat: 5/5 при 0–1 мин, 0/5 при 5–15 мин;
- sockscan: 5/5 при всех задержках, состояние CLOSE;
- полезная нагрузка: 1 из 128 NET-маркеров;
- повторная серия: 0/330/0 без нагрузки, 0/161/0 с нагрузкой.

Патч Volatility: `patches/sockscan-2.28.2-none-check.patch`.
Версии пакетов: `data/baseline.txt`.

Подробнее — `docs/results.md`. ПЗ — `docs/ПЗ_Курсовая_ЛР38.pdf`.
