# ZutrittskontrolleMobil25

```sh
source env/bin/activate
daphne -b 127.0.0.1 -p 8000 ZutrittskontrolleMobil25.asgi:application
```
Tests (hardware driver is excluded, it only imports on the Raspberry Pi):

```sh
python manage.py test api core.tests
```
