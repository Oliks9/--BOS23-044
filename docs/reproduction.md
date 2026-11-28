# Запуск

host-3:

```
python3 ladder.py --span 300 --step 20 --mode blocks --tag a002 \
  --remote user@192.168.38.4:/mnt/data/v2_repeats
```

host-4:

```
vol -s ~/lab38/symbols -f ram.lime linux.psscan  > psscan.txt
vol -s ~/lab38/symbols -f ram.lime linux.sockstat > sockstat.txt
vol -s ~/lab38/symbols -f ram.lime linux.sockscan > sockscan.txt
python3 analyze.py run_*/
```

Образ по SSH, без записи на диск host-3. Между прогонами перезагрузка.
