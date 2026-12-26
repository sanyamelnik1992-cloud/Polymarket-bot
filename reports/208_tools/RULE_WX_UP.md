Written 26 Dec 2026, 12:16 UTC, before the dearer bids of any weather market after 31 July 2026 or of last winter's books were opened (for the months August - December only the bids at 12 / 6 / 3 cents have been seen, reports/192).
Seen: 1 April - 31 July 2026, side "No", $5 at 60 / 50 / 40 / 30 / 20 / 12 c and $10 at 6 / 3 c, gap 20 c, sold at 90 % of the old price or held: $148 -> +$98 a day (+66 %, t by event 10.8), 4 of 4 months; with every order of the
second after the fall counted $413 -> +$111 (+27 %, t 9.4).

Rule X: the daily temperature markets (highest and lowest), only the side "No"; a bid rests while the best bid of "No" is >= 20 c above it (placed after 1 s, gone when nearer than 18 c); the eight prices above; one purchase a price and
market; sold when somebody sells at >= 90 % of the old price again, else held to the end. `sim.run(strict=True)` = gone at once, `sim.run(pull=1)` = every order of the second after the fall reaches us as well.

Test 1: public trades of the markets that ended 1 August - 19 November 2026 (`t_wxmid_*`). Passed: gone at once >= +30 % of the money, t by event >= 4, t by day >= 3, 4 of 4 months in plus (November counts), and with every order of the
second after >= +5 % and t by event >= 2.
Test 2: public trades of 20 November - 24 December (`t_weather_*`). Passed: gone at once >= +25 %, t by event >= 2, without the 5 best purchases in plus, and with every order of the second after > 0.
Test 3: the real books of last winter (October 2025 - March 2026, `wxbk.py`, purchases proven by the book, the bid gone 0.15 s after the fall). Passed: >= +20 %, t by event >= 2.5, and gone 0.5 s after the fall > 0.
A price by itself is "good" when it is in plus in all three tests and t >= 1.5 in at least two of them. If all three pass: a proposal for a small live test, never money at once.

## Дополнение, записано 26 Dec 2026 14:31 UTC — до загрузки данных
Замечено: лента (tape.py) обрывается через 2 часа после записанного конца рынка (12:00 UTC дня), а рынки городов Америки торгуются до ночи (закрытие через 15–21 час).
Все прошедшие проверки сделаны только на времени «до 14:00 UTC дня рынка». Поэтому:
1. Живой бот снимает заявки через 2 часа после записанного конца, пока следующая проверка не пройдена.
2. Проверка 4 (новые данные: сделки от конца + 2 ч до закрытия рынка биржей, сторона «Нет», заявки 12 / 6 / 3 цента по $5 / $10 / $10, зазор 20 ц, продажа по 90 % старой цены, как раньше):
   период 1 Aug – 24 Dec 2026, один взгляд. Прошла, если
   а) заявка, снятая сразу (S): сумма > 0 и t по событиям >= 2;
   б) все поздние продавцы той же секунды сосчитаны (SW): сумма >= 0;
   в) в плюсе не меньше 3 из 5 месяцев (S).
   Не прошла – бот стоит только до 14:00 UTC дня рынка.

## Дополнение, записано 26 Dec 2026 14:47 UTC — проверка 5, запись с миллисекундами
Просмотрено до записи этого правила: первые 0,5 ч записи (1 499 сделок, ни одной покупки лесенки).
Вопрос: какая часть поздних продаж (тех, что по публичной ленте попали бы в нас в ту же или следующую секунду) приходит, пока заявка ещё не ушла.
Данные: `rec_wx.py`, все рынки температуры, 26 Dec 14:22 UTC – 27 Dec 14:00 UTC; лесенка бота 12 / 6 / 3 цента на $4 / 8 / 8, только «Нет»; `wx_ms.py 60` (снятие за 60 мс, столько показала репетиция и живые боты).
Прошла, если из долларов поздних продаж в первые 2 с после падения не больше трети приходит за первые 60 мс (нужно не меньше 5 поздних покупок). Меньше 5 поздних покупок – вопрос остаётся открытым, и ответ даст только живой тест с его пределом.
Провал (больше трети) – бот не предлагается к запуску, пока снятие не станет быстрее.

## Результаты (вписаны 26 Dec 2026 14:57 UTC, каждая проверка просмотрена один раз)
1. 1 Aug – 19 Nov: сразу $89.5 → +$57.1 в день (+64 %, t по событиям 7.0), 4 месяца из 4; каждый поздний продавец $353 → +$38.9 (+11 %, t 3.9). Прошла.
2. 20 Nov – 24 Dec: сразу $49.3 → +$18.9 (+38 %, t 4.1, по дням 3.3); каждый поздний +$3.6 (+1 %). Прошла.
3. Настоящие стаканы Oct 2025 – Mar 2026, снятие 0.15 с: $3 768 → +$5 686 (+151 %, t 5.4), каждая из восьми цен t ≥ 3.0. Прошла.
4. От конца + 2 ч до закрытия, 1 Aug – 24 Dec, 12/6/3 по $5/10/10: S 328 покупок $1 052 → +$2 828 (+269 %, t 5.5), 5 месяцев из 5; SW 1 782 покупки $4 585 → +$3 957 (+86 %, t 4.4), 5 из 5. Прошла (wx_late.out).
   Поэтому заявки стоят до закрытия рынка биржей (не дольше 24 ч после записанного конца, `TEMP_AFTER_S`).
