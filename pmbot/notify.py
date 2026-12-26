"""Human-friendly Telegram messages (HTML parse mode, Russian) for the control bot and the trading bots' alerts.

Everything here only formats: data comes from pmbot.ops (journals, risk state files, systemd). Every value that is
not ours (reasons, errors, keys) goes through esc() so it cannot break the HTML.
"""
import html
import math
import os
import time
from datetime import datetime, timezone

from . import makerstats, ops

# unit -> (icon, letter, short name). Paired bots share a colour: C is A + strict filter, D is B + strict filter.
BOTS = {
    "pmbot-5m": ("🔷", "A", "основной (модель, 4¢)"),
    "pmbot-5m-b": ("🔶", "B", "1¢ от середины"),
    "pmbot-5m-c": ("🔹", "C", "A + строгий фильтр"),
    "pmbot-5m-d": ("🔸", "D", "B + строгий фильтр"),
    "pmbot-5m-e": ("🧪", "E", "paper-близнец живого"),
    "pmbot-5m-f": ("🧬", "F", "v3: у лучшей цены + дисбаланс очереди"),
    "pmbot-5m-g": ("🥇", "G", "v3 + первыми в очереди, без фильтров модели"),
    "pmbot-5m-g2": ("⭐", "G2", "G + заявки только на фаворита (paper)"),
    "pmbot-5m-h": ("🛡", "H", "v3 + строгий фильтр дисбаланса 0.50/0.60"),
    "pmbot-5m-live": ("💰", "LIVE", "реальные деньги на копейки (v3, BTC, 5 акций, стоп −$2/день)"),
    "pmbot-lock": ("🎯", "L", "TWAP-lock: решённая сторона в последнюю минуту, только p ≥ 0.99, цена 0.90–0.98 (paper)"),
    "pmbot-lock-wide": ("🎲", "L2", "TWAP-lock + спорные окна 0.50–0.98 (paper, эксперимент)"),
    "pmbot-lock-15": ("⏳", "L15", "TWAP-lock на 15-минутных рынках, те же фильтры (paper)"),
    "pmbot-lock-maker": ("🪤", "LM", "TWAP-lock мейкером: заявка на решённую сторону ≤0.98 (paper)"),
    "pmbot-lock-tier-wide": ("🧪", "Ступени без фильтров · L4", "старое правило без защит + цены от 0.50: для сравнения (paper)"),
    "pmbot-lock-tier": ("🪜", "Ступени · L3", "то же правило, что на реальных деньгах, без денег (paper-близнец)"),
    "pmbot-lock-maker2": ("🧲", "LM2", "LM с заявкой ≤0.96 и строгим фильтром Binance (paper)"),
    "pmbot-lock-maker3": ("🧲", "Мейкер · LM3", "та же сторона, но заявкой в стакан и без комиссии (paper)"),
    "pmbot-lock-tier-pb": ("⚡", "Ступени на быстрых ценах · L3-PB", "правило «Ступени» с новым потоком цен биржи, на 0.25 с раньше (paper)"),
    "pmbot-lock-tier-late": ("🌙", "Ступени + поздняя нижняя · L3-late", "«Ступени» плюс дешёвые входы (до 0.91) только с 260-й секунды: проверка, возвращать ли их (paper)"),
    "pmbot-lock-15-tier": ("⏳", "Ступени 15 мин · L3-15", "правило «Ступени» на 15-минутных рынках (paper)"),
    "pmbot-lock-15-alt": ("🪙", "Ступени 15 мин · новые монеты", "то же правило 15 минут на DOGE, BNB, HYPE: проверка перед реальными деньгами (paper)"),
    "pmbot-lock-99": ("🎯", "Снайпер · L99", "то же правило, что на реальных деньгах, без денег (paper-близнец)"),
    "pmbot-lock-99-live": ("🎯", "Снайпер · 5 мин", "почти решённая сторона по 0.96–0.99 в последнюю минуту"),
    "pmbot-lock-99-sigma": ("🎯", "Снайпер · гибкая пауза", "правило Снайпера, но пауза после скачка Binance по волатильности: больше "
                            "входов? Экзамен: 300 входов (отчёт 88)"),
    "pmbot-maker": ("🏦", "Мейкер · 5 мин", "заявки на обе стороны BTC 5 мин чуть ниже справедливой цены по Binance "
                    "(paper; выключен 26 ноя: живой тест идёт по осторожному варианту, отчёт 94)"),
    "pmbot-maker-safe": ("🏦", "Мейкер осторожный · 5 мин", "симметричные заявки не выше середины стакана (paper; выключен 26 ноя, "
                         "заменён на v2, отчёты 94–95)"),
    "pmbot-maker-v2": ("🏦", "Мейкер v2 · 5 мин", "заявки в основном на фаворита, ниже середины стакана, не против движения Binance, "
                       "со 100-й секунды окна: бумажный близнец живого теста (отчёт 95)"),
    "pmbot-maker-v3": ("🏦", "Мейкер v3 · 5 мин", "v2, но заявка не ближе к справедливой цене, чем она проходит за 1.5 секунды (в конце окна и в "
                       "беспокойные минуты шире): меньше сделок, меньше проигрышей (paper, отчёт 96)"),
    "pmbot-maker-v4": ("🏦", "Мейкер v4 · 5 мин", "v2 с 30-й секунды, аутсайдер на 5 ц под ценой, до 50 акций на сторону при тех же 5 без пары: "
                       "много пар Up+Down за окно, как у крупных мейкеров (paper, отчёт 103)"),
    "pmbot-maker-v5": ("🏦", "Мейкер v5 · 5 мин", "как у прибыльных мейкеров: v4 без центра 0.40–0.60, заявки до 0.90, сторона молчит 3 с "
                       "после рывка Binance против неё (paper, отчёт 104)"),
    "pmbot-maker-v2f": ("🏦", "Мейкер v2 быстрый · 5 мин", "то же правило, что у v2 и у живого теста, но заявка и отмена на бирже за 40 мс вместо 150 / 190: "
                        "сколько денег стоит скорость (paper, отчёт 105)"),
    "pmbot-maker-v7": ("🏦", "Мейкер v7 лесенка · 5 мин", "три заявки на сторону на разной глубине, которые стоят и не бегают за ценой; сигнал по "
                       "фьючерсам Binance; всё, что надо убрать, снимается одним запросом; честная бумага (paper, отчёт 112)"),
    "pmbot-maker-v7e": ("🏦", "Мейкер v7e лесенка, снимает раньше · 5 мин", "та же лесенка, но заявка снимается, когда до неё осталось 70 % глубины (у v7 — 50 %), "
                        "и минимальные глубины 4 / 6 / 8 ц: меньше «устаревших» исполнений; честная бумага (paper, отчёт 115)"),
    "pmbot-maker-v7f": ("🏦", "Мейкер v7f лесенка, снимает ещё раньше · 5 мин", "то же, но глубже и ещё раньше: 85 % глубины, ступени 1.5 / 2.25 / 3 секундных хода, "
                        "минимум 5 / 7 / 9 ц; честная бумага (paper, отчёт 115)"),
    "pmbot-maker-v8": ("🏦", "Мейкер v8 лесенка: шлюз по разрыву, защита ленты · 5 мин", "лесенка v7, но заявки только там, где справедливая цена и mid стакана расходятся "
                       "не меньше чем на 4 ц; снимает всё, пока лента Binance опаздывает; отмена в своей задаче; честная бумага (paper, отчёт 117)"),
    "pmbot-maker-v2n": ("🏦", "Мейкер v2 на NEX · 5 мин", "правило живого теста на честной бумаге, но заявки ставятся и снимаются так быстро, как на новом движке NEX (замер 19 декабря: снятие ~50 мс вместо 0,4–1,5 с); paper, отчёт 155"),
    "pmbot-maker-v8n": ("🏦", "Мейкер v8 лесенка на NEX · 5 мин", "лесенка v8 на честной бумаге со скоростью NEX (замер 19 декабря); paper, отчёт 155"),
    "pmbot-maker-v2nx": ("🏦", "Мейкер v2 быстрый на NEX · 5 мин", "v2 на NEX, но смотрит фьючерсы Binance и снимает заявку на первом же тике, после которого она дороже честной цены; сравнение с v2n на тех же окнах; paper, отчёт 156"),
    "pmbot-maker-v2h": ("🏦", "Мейкер v2 честный · 5 мин", "правило живого теста на честной бумаге: биржа отвечает так же медленно, как отвечала "
                        "вживую (дольше всего, когда цена двигается), очередь и исполнения как на реальных деньгах; должен повторить минус живого (paper, отчёт 110)"),
    "pmbot-maker-v3h": ("🏦", "Мейкер v3 честный · 5 мин", "широкое правило v3 (заявка не ближе, чем цена проходит за 1.5 секунды) на честной бумаге: "
                        "кандидат, который не зависит от скорости отмены (paper, отчёт 110)"),
    "pmbot-maker-v6": ("🏦", "Мейкер v6 · 5 мин", "только фаворит: заявки на сторону, которую рынок и модель ценят от 0.60 до 0.90, без андердога "
                       "и центра книги, до 15 акций без пары (paper, отчёт 105)"),
    "pmbot-maker-live": ("🏦", "Мейкер · живой тест", "заявки на обе стороны BTC 5 мин на минимуме биржи: сколько реально "
                         "исполняется и сколько платит биржа мейкеру; тест 2 со стопом −$20 (отчёты 94, 100)"),
    "pmbot-lock-live": ("🪜", "Ступени · L3", "решённая сторона в последнюю минуту, только уверенность от 99% по цене до 0.98 (10 акций; страховка при развороте; стоп −$5/день)"),
    "pmbot-lock-15-live": ("⏳", "Ступени · 15 мин", "в последнюю минуту"),
    "pmbot-rewards": ("🎁", "Награды · R", "заявки рядом с ценой на рынках с пулами наград, после исполнения сразу хедж (paper)"),
    "pmbot-weather-rec": ("🌡", "Погода · запись", "данные рынков температуры: сводки METAR, стаканы, прогнозы; без заявок"),
    "pmbot-feedrec": ("📡", "Гонка источников цены", "какой источник показывает движение раньше Binance (отчёт 87); без заявок"),
    "pmbot-release-rec": ("🗞", "Запись ФРС и CPI", "стаканы и сделки рынков Polymarket вокруг решения ФРС 9 дек и CPI 10 дек, когда цифра появляется у источника (отчёт 119); без заявок"),
    "pmbot-findaily": ("🏦", "Финансы · дневные", "бумажный логгер: фаворит 0.85–0.95 за 10 мин до закрытия биржи, покупка по реальным ask (отчёты 118, 119); без заявок"),
    "pmbot-gpu-index": ("🎛", "Видеокарты · индекс", "бумага: цена аренды видеокарт на бирже Perps догоняет свой суточный индекс с опозданием; раз в час, без заявок и ключей (отчёт 165)"),
    "pmbot-hoops": ("🏀", "Почти решённый матч", "бумага: студенческий баскетбол США, лидер за последние минуты матча, когда его шанс по счёту от 98 %, а цена ниже; покупка по живым стаканам, без заявок и ключей (отчёт 173)"),
    "pmbot-soccer": ("⚽", "Сколько голов", "бумага: футбол, второй тайм; ставит «голов будет меньше», когда шанс по счёту и минуте от 98 %, а цена ниже; покупка по живым стаканам, без заявок и ключей (отчёт 172)"),
    "pmbot-dota": ("🎮", "Почти решённая игра", "бумага: киберспорт, Dota 2; лидер игры, когда его шанс по минуте и золоту от 98 % (и отдельно от 95 %), а цена ниже; покупка по живым стаканам, без заявок и ключей (отчёт 189)"),
    "pmbot-dates": ("📅", "Вопросы с датой", "бумага: «случится ли до такого-то числа?»; покупает «ничего не случится», когда эта сторона за сутки упала с 0.90+ до 0.65–0.85, продаёт по 0.93 или ждёт выплаты; без заявок и ключей (отчёт 169)"),
    "pmbot-stocks": ("📈", "Акции США", "бумага: рынки «закроется ли акция выше уровня / вверх или вниз» в их последний день; сторона с шансом по истории от 99.5 % по цене 0.95–0.99, до выплаты; без заявок и ключей (отчёт 170)"),
    "pmbot-dips": ("🕳", "Резкий провал", "бумага: в тихом рынке (без спорта и цен) сторона вдруг подешевела на 20+ центов против цены часовой давности; покупает её из стакана (сразу первым или вслед за чужой покупкой) и продаёт почти по старой цене или через сутки; без заявок и ключей (отчёт 171)"),
    "pmbot-latprobe": ("⏱", "Замер биржи", "заявки по 5 акций на 20+ ц ниже цены: как быстро биржа снимает заявку в движении, теперь на новом движке NEX (отчёты 119, 153); реальные заявки, риск ≤ $1.5"),
    "pmbot-rewards-live": ("🧪", "Награды · живой тест", "РЕАЛЬНЫЕ ДЕНЬГИ: один рынок, две заявки ≈$20, один час; читает долю и начисления с биржи"),
    "pmbot-arb": ("⚖️", "ARB", "арбитраж 5m/15m на копейки (только гарантированные комплекты)"),
    "pmbot-hourly": ("⏱", "H", "часовой тейкер"),
    "pmbot-lock-early": ("🌅", "Ранний снайпер 5 мин", "BTC, SOL, XRP: лидер за 3–1 минуты до конца, только по 0.985–0.99, отрыв ≥ 4 сигм за час (paper, отчёты 80–81)"),
    "pmbot-lock-15-early": ("🌄", "Ранний снайпер · 15 мин", "то же правило без денег (бумажный близнец живого)"),
    "pmbot-lock-1h-tier": ("🪜", "Ступени · 1 час", "часовые рынки, 7 монет: правило живых «Ступеней · 15 мин» в последнюю минуту часа, четыре ступени цены 0.91–0.98 (paper, отчёт 121)"),
    "pmbot-lock-1h-early": ("🕰", "Ранний снайпер · 1 час", "часовые рынки, 7 монет: лидер за 15–1 минуту до конца часа, только по 0.985–0.99, отрыв ≥ 4 сигм (paper, отчёты 107–108)"),
    "pmbot-lock-4h-early": ("🕰", "Ранний снайпер · 4 часа", "4-часовые рынки, 7 монет: лидер за последние 2 часа окна, только по 0.985–0.99, отрыв ≥ 4 сигм (paper, отчёт 113)"),
    "pmbot-lock-1d-early": ("🕰", "Ранний снайпер · сутки", "суточные рынки Up/Down (12:00–12:00 по Нью-Йорку), 7 монет: лидер за последние 2 часа, только по 0.985–0.99, отрыв ≥ 4 сигм (paper, отчёт 113)"),
    "pmbot-lock-1h-early-live": ("🕰", "Ранний снайпер · 1 час", "BTC/ETH/SOL/XRP за 15–1 минуту до конца часа по 0.985–0.99"),
    "pmbot-lock-4h-early-live": ("🕰", "Ранний снайпер · 4 часа", "BTC/ETH/SOL/XRP в последние 2 часа по 0.985–0.99"),
    "pmbot-lock-1d-early-live": ("🕰", "Ранний снайпер · сутки", "BTC/ETH/SOL/XRP в последние 2 часа по 0.985–0.99"),
    "pmbot-lock-15-early-alt": ("🌄", "Ранний снайпер 15 мин · BNB DOGE HYPE", "правило живого раннего снайпера на трёх новых монетах (paper, отчёт 109)"),
    "pmbot-lock-15-early-stop": ("🌄", "Ранний снайпер 15 мин · с продажей", "правило живого раннего снайпера, но позиция продаётся, когда рынок развернулся (продают нашу сторону по 0.80 и ниже); сравнение с близнецом, который держит до конца (paper, отчёт 114)"),
    "pmbot-range": ("🎚", "Диапазоны", "дневные диапазоны «цена BTC / ETH в 12:00»: уже решённая корзина за последние 2 часа по 0.95–0.99, отрыв ≥ 2.5 сигмы (paper, отчёт 121)"),
    "pmbot-daily-live": ("📅", "Дневные рынки", "«цена в 12:00 по Нью-Йорку»: решённая сторона за последние 2 часа по 0.95–0.99, когда она дешевле своего шанса по истории"),
    "pmbot-traps": ("🪤", "Ловушки · бумага", "тихие рынки: заявка на 20 центов ниже лучшей цены на каждом из них, без денег"),
    "pmbot-traps-live": ("🪤", "Ловушки", "тихие рынки и финансы: дешёвые заявки по 15 и 5 центов (на «Нет» вдвое меньше), каждая стоит, только пока цена на 25 центов выше неё; что купили, продаём по прежней цене, через сутки по рынку"),
    "pmbot-traps-games-live": ("🪤", "Ловушки: спорт", "матчи ближайших двух суток: дешёвые заявки по 15 и 5 центов, каждая стоит, только пока цена на 25 центов выше неё; что купили, продаём по прежней цене, за 10 минут до начала игры по рынку"),
    "pmbot-traps-ingame-live": ("🪤", "Ловушки: во время игры", "матчи, пока они идут (все, кроме боёв, MLB и НБА): дешёвые заявки по 6, 3 и 2 цента, только под стороной, которая стоит от 40 центов; цена вернулась – продаём, не вернулась – держим до конца матча"),
    "pmbot-traps-mid-live": ("🪤", "Ловушки: средние", "матчи, пока они идут (без НБА): заявки по 20 и 12 центов со своими деньгами, каждая стоит, только пока цена на 30 центов выше неё; купленное сразу выставляем на продажу чуть дешевле других продавцов"),
    "pmbot-traps-top-live": ("🪤", "Ловушки: верхние", "теннис, киберспорт, баскетбол и другие матчи, пока они идут (без футбола, НХЛ, НФЛ и НБА): заявки по 60, 50, 40 и 30 центов по 5 акций, каждая стоит, только пока цена на 20 центов выше неё; купленное сразу выставляем на продажу чуть дешевле других продавцов"),
    "pmbot-traps-updown-live": ("🪤", "Ловушки: вверх/вниз", "короткие рынки «вверх или вниз» (золото, серебро, нефть, газ, HYPE, BNB, DOGE, XRP, ZEC; от 5 минут до 4 часов): дешёвые заявки по 12, 6 и 3 цента, каждая стоит, только пока цена на 20 центов выше неё; цена вернулась – продаём, не вернулась – держим до конца окна"),
    "pmbot-traps-wide-live": ("🪤", "Ловушки: остальные рынки", "рынки, которым осталось меньше недели (цены монет на дату, культура, «сколько твитов», «что скажет», дневные «вверх или вниз», турниры): дешёвые заявки по 12, 6 и 3 цента, каждая стоит, только пока цена на 20 центов выше неё; цена вернулась – продаём, не вернулась – держим до конца рынка"),
    "pmbot-traps-weather-live": ("🪤", "Ловушки: погода", "рынки «самая высокая / низкая температура в городе за день»: дешёвые заявки по 12, 6 и 3 цента только на «Нет», каждая стоит, только пока цена на 20 центов выше неё; цена вернулась – продаём, не вернулась – держим до конца рынка"),
    "pmbot-pairs-live": ("⚖️", "Пары", "матчи, пока они идут (футбол, баскетбол без НБА, хоккей): по небольшой заявке на оба исхода чуть ниже лучшей цены; что купили, сразу продаём по лучшей цене продажи"),
    "pmbot-traps-ingame": ("🪤", "Ловушки: во время игры · бумага", "то же правило без денег: пять заявок покрупнее, всё купленное держим до конца матча"),
    "pmbot-traps-games": ("🪤", "Ловушки: спорт · бумага", "матчи ближайших двух суток: заявка на 20 центов ниже лучшей цены на каждом рынке, до начала игры, без денег"),
    "pmbot-restbids-live": ("🪝", "Заявки заранее", "дневные рынки «цена в 12:00 по Нью-Йорку»: заявки на почти решённый исход на 3 и 8 центов дешевле его честного шанса, держим до конца"),
    "pmbot-daily": ("📅", "Дневные рынки", "то же правило без денег (бумажный близнец, отчёт 162)"),
    "pmbot-daily-wide": ("📅", "Дневные рынки · шире", "бумага: ещё и фавориты по 0.70–0.95, если они хотя бы на 8 центов дешевле шанса по истории (отчёт 163)"),
    "pmbot-daily-long": ("📅", "Дневные рынки · заранее", "бумага: те же почти решённые ставки за 8–2 часа до конца, со своей таблицей шансов (отчёт 166)"),
    "pmbot-hour-above": ("⏰", "Часовой порог", "бумага: часовые рынки «BTC / ETH выше X» по 0.20–0.79, если сторона хотя бы на 3 цента дешевле шанса по истории (отчёт 164)"),
    "pmbot-hour-above-live": ("⏰", "Часовой порог", "часовые рынки «BTC / ETH выше X»: сторона, которая хотя бы на 3 цента дешевле своего шанса по истории"),
    "pmbot-dips-live": ("🕳", "Резкий провал", "в тихом рынке сторона вдруг подешевела на 20+ центов: повторяет покупки бумажного бота, продаёт сразу, когда за неё снова дают почти старую цену"),
    "pmbot-lock-touch": ("📍", "Касание", "рынки «достигнет ли цена X»: сразу после касания уровня на Binance покупка «ДА» ниже 0.99, гонка за секунды (paper, отчёт 120)"),
    "pmbot-above": ("🎯", "Дневной порог", "дневные рынки «BTC / ETH выше X»: уже решённая сторона за последние 2 часа по 0.95–0.99, отрыв ≥ 3 сигм (paper, отчёт 109)"),
    "pmbot-lock-fair": ("⚡", "Перехватчик · 5 мин", "закрыт 24 ноя: дешёвые цены забирают быстрее нас (отчёты 86, 87)"),
    "pmbot-lock-fair-live": ("⚡", "Перехватчик · 5 мин", "сторона, которая в стакане на 15¢+ дешевле цены по Binance (остановлен 23 ноя, отчёт 86)"),
    "pmbot-lock-fair-fut": ("⚡", "Перехватчик 5 мин · фьючерсы", "то же правило, но сигнал по фьючерсам Binance (они обычно двигаются раньше): сравнение с обычным (paper)"),
    "pmbot-lock-15-fair": ("⚡", "Перехватчик 15 мин", "то же на 15-минутках: за 14–1 минуты до конца (paper, отчёт 83)"),
    "pmbot-lock-15-early-live": ("🌄", "Ранний снайпер · 15 мин", "за 5–2 мин до конца по 0.98–0.99 (BTC по 0.991–0.995)"),
    "pmbot-hourly-last": ("🕐", "Часовые · последняя минута", "часовые рынки BTC/ETH: вход в последнюю минуту, когда цена Binance далеко от открытия часа (paper)"),
    "pmbot-recorder": ("📼", "REC", "рекордер"),
    "pmbot-tg": ("🤖", "TG", "телеграм-бот"),
}
PAIRS = [("pmbot-5m-c", "pmbot-5m"), ("pmbot-5m-d", "pmbot-5m-b")]   # (variant, its control)
# Paper bots that run exactly the rule of a live bot (shown right under "real money" so the two can be compared at a glance)
TWINS = {"pmbot-lock-tier": "pmbot-lock-live", "pmbot-lock-99": "pmbot-lock-99-live", "pmbot-lock-15-tier": "pmbot-lock-15-live",
         "pmbot-lock-15-early": "pmbot-lock-15-early-live",
         "pmbot-lock-1h-early": "pmbot-lock-1h-early-live", "pmbot-lock-4h-early": "pmbot-lock-4h-early-live",
         "pmbot-lock-1d-early": "pmbot-lock-1d-early-live",
         "pmbot-daily": "pmbot-daily-live",
         "pmbot-lock-fair": "pmbot-lock-fair-live",
         "pmbot-maker-v2": "pmbot-maker-live",
         "pmbot-5m-e": "pmbot-5m-live"}
# Live units whose closed windows come as ONE summary an hour instead of a message each (the Перехватчик closes dozens of
# windows a day, half of them lost). 22 Nov the owner saw only the stop message and no trade at all (reports/83 section 13).
QUIET_SETTLES = {"pmbot-lock-fair-live", "pmbot-hour-above-live", "pmbot-pairs-live"}
# Live units whose closed windows are NOT sent one by one nor as an hourly summary: their own periodic report carries them (the
# maker's `mm_report` every 30 minutes, reports/95 section 10; owner 26 Nov: "добавь какой то отчет по мейкеру в тг")
REPORTED_UNITS = {"pmbot-maker-live"}
GROUPS = [("live", "💰 <b>РЕАЛЬНЫЕ ДЕНЬГИ</b>"), ("twin", "📄 <b>БУМАГА · близнецы живых</b> (то же правило, без денег)"),
          ("lab", "🧪 <b>БУМАГА · эксперименты</b>")]
# What /status and the digest list (reports/88, owner 23 Nov: "те стратегии от которых мы отказались не отображать, хорошо разделить
# то что уже работает на реальных деньгах и то что тестируем, если тест выключаем оно там не отображается ... пометь стратегии
# которые мы отложили или еще не доделали"): only units in these states; a stopped LIVE unit that closed windows today only adds
# to the day's real-money total, which stays complete.
RUNNING = ("active", "activating", "deactivating", "failed")
# Strategies that are shelved or being built (not running): the end of /status, one line each. Keep it short and current.
SHELF = [
    ("🛠", "Больше входов для «почти решённых»", "на бумаге: часовые, 4-часовые и суточные Up/Down (7 монет), «Дневные рынки · заранее» и «· шире», "
                                                   "«Часовой порог» (отчёты 107, 113, 163, 164, 166)"),
]


def _shares_word(n):
    n = int(n)
    if n % 10 == 1 and n % 100 != 11:
        return "акция"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "акции"
    return "акций"


def price_feed(conf):
    """reports/159: the price a lock bot with this config decides on right now: "chainlink", "pyth", or "" (Chainlink wanted, but the server has
    no key: the bot sees no price and does not trade). The same choice as lock.resolve_cl_feed, without importing the bot."""
    feed = (conf.get("execution") or {}).get("cl_feed")
    key = (os.environ.get("PMBOT_CHAINLINK_API_KEY") or "").strip()
    if feed == "pyth" or (feed == "auto" and not key):
        return "pyth"
    return "chainlink" if key else ""


# Live units with their own test money (reports/162, 164): their stops do not touch the other bots
OWN_BUDGET_UNITS = ("pmbot-daily-live", "pmbot-hour-above-live")
# These zones resolve by the Binance candle: they never wait for a Chainlink key (reports/109, 120, 121, 162)
BINANCE_ZONES = ("above", "range", "touch", "daily", "hour")


def limits(unit):
    """Show configured requests, concurrent windows and the unit's own stop."""
    cfg = ops.unit_config(unit)
    c = ops.load_toml(cfg) if cfg else {}
    rest = c.get("rest")
    if rest:                                                          # reports/168: resting bids with their own test money
        return (f"{rest['shares']:g} {_shares_word(rest['shares'])} на заявку · заявки и позиции вместе до {rest['max_usd']:g}$ · "
                f"тест остановится при −{rest['test_stop']:g}$")
    mir = c.get("mirror")
    if mir:                                                           # reports/190: repeats the purchases of a paper bot with its own test money
        return (f"около {mir['shares']:g} {_shares_word(mir['shares'])} на покупку, до {mir['usd']:g}$ · в рынке до {mir['max_usd']:g}$ · "
                f"тест остановится при −{mir['test_stop']:g}$")
    tr = c.get("traps")
    if tr and (c.get("execution") or {}).get("mode") == "live":       # reports/174: many far bids behind one balance
        size, more = f"{tr['shares']:g} {_shares_word(tr['shares'])} на заявку", ""
        if tr.get("rungs") or tr.get("cheap"):                       # a ladder: deeper and bigger bids in every market side (reports/179: or bids at fixed cheap prices)
            u = [x[1] for x in (tr.get("rungs") or []) + (tr.get("cheap") or [])]
            size = f"лесенка из {len(u)} заявок по {min(u):g}–{max(u):g}$" if min(u) < max(u) else f"по {len(u)} дешёвые заявки на {u[0]:g}$" + (f" (на «Нет» {u[0] * tr['no_x']:g}$)" if (tr.get("no_x") or 1) != 1 else "")
            more = f" (один обвал может добавить до {sum(u):g}$)"
        return (f"{size}, до {tr['max_bids']:g} заявок · купленного не больше {tr['max_positions_usd']:g}${more} · "
                f"тест остановится при −{tr['test_stop']:g}$")
    pr = c.get("pairs")
    if pr and (c.get("execution") or {}).get("mode") == "live":       # reports/194: a bid on each outcome, one lot a market
        return (f"{pr['shares']:g} {_shares_word(pr['shares'])} на заявку, до {pr['max_markets']:g} рынков · купленного не больше {pr['max_positions_usd']:g}$ · "
                f"тест остановится при −{pr['test_stop']:g}$")
    lk, rk = c.get("lock") or {}, c.get("risk") or {}
    pyth = price_feed(c) == "pyth"
    most = ((c.get("execution") or {}).get("pyth_max_shares") or 0) if pyth else 0     # reports/159: the smaller size while on Pyth
    parts = []
    if rk.get("min_signal_p"):
        parts.append(f"оценка модели от {rk['min_signal_p'] * 100:g}%")
    if rk.get("profit_only"):
        parts.append("только из подтверждённой прибыли")
    sh = (c.get("maker") or {}).get("shares") or lk.get("shares")       # the maker's bids: [maker] shares
    if sh:
        cap = rk.get("max_request_shares") or 0                      # reports/154: the sizes as live really asks them
        big, big_p = lk.get("big_shares") or 0, lk.get("big_shares_p") or 0

        def asked(n):
            n = min(n, most) if most else n
            return min(n, cap) if cap else n
        tiers = lk.get("tiers") or []
        if big > sh and big_p and tiers and big_p <= min(t[0] for t in tiers) + 1e-9:   # every tier buys big (reports/93, 124)
            text = f"{asked(big):g} {_shares_word(asked(big))}"
            if lk.get("big_calm_s") and asked(sh) < asked(big):
                text += f" ({asked(sh):g} сразу после тревоги Binance)"
        else:
            text = f"{asked(sh):g} {_shares_word(asked(sh))}"
            if big > sh and big_p and asked(big) > asked(sh):
                text += f" ({asked(big):g} при {big_p * 100:.0f}%+)"
        caps = lk.get("asset_shares") or {}                          # reports/124: a coin that keeps a smaller size
        coins = lk.get("assets") or []
        if caps and coins and set(caps) >= set(coins) and len({caps[a] for a in coins}) == 1:   # reports/138: every coin one small size
            n = asked(caps[coins[0]])
            text = f"{n:g} {_shares_word(n)}"
        else:
            small = {a: asked(n) for a, n in caps.items() if asked(n) < asked(max(sh, big))}
            if small:
                text += ", " + ", ".join(f"{a.upper()} {n:g}" for a, n in sorted(small.items()))
        if cap:
            parts.append(f"запрос до {text}")
        else:
            parts.append(("план " if rk.get("peer_budget") == "enforce" else "") + text)
        if pyth:
            parts.append("цены Pyth")
    if lk.get("zone") in ("daily", "hour") and rk.get("peer_open_limit"):       # reports/162, 164: its own test money
        parts += [f"в рынке до {rk['peer_open_limit']:g}$", f"тест остановится при −{rk.get('capital_limit') or rk.get('peer_loss_limit') or 0:g}$"]
    n_windows = rk.get("max_open_entries")
    if n_windows:
        parts.append("одно окно" if n_windows == 1 else f"до {n_windows:g} окон одновременно")
    if rk.get("daily_loss_limit") and (not rk.get("max_request_shares") or
                                       rk["daily_loss_limit"] < rk.get("peer_loss_limit", 0)):
        prefix = "личный " if rk.get("peer_loss_limit") else ""
        parts.append(f"{prefix}стоп −${rk['daily_loss_limit']:g} в день")
    return " · ".join(parts)


def _state_mark(s):
    """'🟢 ' for a running bot; otherwise what is wrong with it, followed by ' · '."""
    if s.get("killed"):
        return "⛔ стоп на сегодня · "
    if s.get("peer_stopped"):
        return "🧯 общая пауза до 00:00 UTC · "
    if s["state"] == "active":
        return "🟢 "
    return ops.STATE_RU.get(s["state"], esc(s["state"])) + " · "


def _kill_ru(reason):
    for en, ru in KILL_RU:
        if en in str(reason):
            return ru
    return str(reason)


def _card(s, live):
    """Two or three lines of one running bot in /status."""
    unit = s["unit"]
    icon, name, what = BOTS.get(unit, ("•", unit, ""))
    trades = f"✅{s['wins']} ❌{s['losses']}" if s["settles"] else "сделок пока нет"
    line = f"   {_state_mark(s)}сегодня {money(s['pnl_today'], True)} · {trades}"
    if s["pnl_all"] is not None:
        line += f" · всего {money(s['pnl_all'])} за {len(s['pnl_by_day'])} дн."
    out = [f"{icon} <b>{esc(name)}</b>", line]
    desc = what
    if live:
        lim = limits(unit)
        desc = f"{what} · {lim}" if lim else what
        if s["open_worst"]:
            desc += f" · сейчас в сделке {s['open_worst']:.2f}$"
    if desc:
        out.append(f"   <i>{esc(desc)}</i>")
    if live:
        conf = ops.load_toml(ops.unit_config(unit)) if ops.unit_config(unit) else {}
        if (conf.get("lock") and conf["lock"].get("zone") not in BINANCE_ZONES and not conf.get("maker")
                and not price_feed(conf)):                                            # reports/159: running, but it cannot see a price
            out.append("   🙈 ждёт ключ Chainlink, пока не торгует")
        own = ops.own_budget_line(s)
        if own:
            out.append(f"   🛡 {esc(own)}")
    if s["killed"] and s.get("kill_reason"):
        when = ""
        if s.get("manual_hold"):
            when = " · нужен /restart на следующих сутках"
        elif "daily loss" in str(s["kill_reason"]):
            when = " · включится сам в 00:00 UTC"
        out.append(f"   ⛔ {esc(_kill_ru(s['kill_reason']))}{when}")
    return out


def quiet_summary(unit, q, total, minutes=60, mode="live"):
    """One message for the windows a QUIET_SETTLES unit closed in the last ~hour, with the total since its start."""
    tail, what = " 💰" if mode == "live" else " (paper)", "сделок" if unit == "pmbot-pairs-live" else "окон"      # "Пары" trades inside a market, not once a window
    return (f"{label(unit, False)} · за {minutes} мин: {what} {q['n']} (+{q['won']}/−{q['n'] - q['won']}), итог {money(q['pnl'], True)}{tail}\n"
            f"с запуска: {what} {total['n']} (+{total['won']}/−{total['n'] - total['won']}), итог {money(total['pnl'])}")


MAKER_STATE_RU = {
    "ok": "🟢 работает",
    "kill_file": "⛔ остановлен файлом STOP",
    "killed": "⛔ дневной стоп: убыток за сегодня дошёл до лимита",
    "peer_stop": "🧯 общий предохранитель: живые боты вместе дошли до дневного лимита, пауза до 00:00 UTC",
    "broker_fatal": "⛔ биржа отказала в доступе (401/403)",
    "order_outcome_unknown": "⏸ пауза: исход заявки неизвестен, проверяю биржу",
    "api_backoff": "⏸ пауза: биржа просит подождать (ошибка API)",
    "user_stream_down": "⏸ пауза: нет потока исполнений",
    "heartbeat_down": "⏸ пауза: сердцебиение биржи не проходит",
    "low_balance": "⏸ пауза: на кошельке меньше резерва",
}
MAKER_CANCELS_RU = (("requote", "подвинуто"), ("pause", "пауза Binance"), ("gate", "фильтр стороны"), ("end", "конец окна"),
                    ("limits", "лимиты"), ("trouble", "⚠️ сбои"))


def _cents(x):
    return "—" if x is None else f"{x:+.1f}¢".replace("-", "−")


def maker_report(rec, unit="pmbot-maker-live"):
    """The maker's periodic report (reports/95 section 10): one message for the last `minutes`. `rec` is the journal's `mm_report`."""
    live = rec.get("mode") == "live"
    t1 = rec.get("t1") or time.time()
    out = [f"{label(unit, False)}{' 💰' if live else ' (paper)'} · за {rec.get('minutes', 0)} мин ({hhmm(rec.get('t0') or t1)}–{hhmm(t1)} UTC)",
           MAKER_STATE_RU.get(rec.get("state"), "⚠️ " + esc(rec.get("state"))), ""]
    closed = rec.get("closed", 0)
    out.append("<b>Итог</b>")
    out.append((f"окон с позицией закрыто {closed} (+{rec.get('won', 0)}/−{rec.get('lost', 0)}) · {money(rec.get('pnl'), True)}"
                + (f" · с парой Up+Down: {rec['paired']}" if rec.get("paired") else "")) if closed else "окон с позицией закрыто 0")
    lim = rec.get("day_limit")
    out.append(f"сегодня {money(rec.get('day'), True)}" + (f" (стоп при −{lim:.2f}$)" if lim else "")
               + f" · всего {money(rec.get('total'))} за {rec.get('days', 0)} дн.")
    out += ["", "<b>Заявки</b>"]
    q, n = rec.get("quotes", 0), rec.get("fills", 0)
    out.append(f"окон с заявками {rec.get('windows_quoted', 0)} · поставлено заявок {q} · исполнений {n}" + (f" ({100 * n / q:.1f}%)" if q else ""))
    if n:
        side = (f" · фаворит {rec['fav']} · аутсайдер {rec['dog']}" if rec.get("fav") or rec.get("dog") else "")
        out.append(f"куплено {rec.get('shares', 0):g} акций по {rec.get('avg_price') or 0:.2f} (Up {rec.get('up', 0):g} · Down {rec.get('dn', 0):g}){side}")
        extra = []
        if rec.get("edge_c") is not None:
            extra.append(f"ниже модельной цены на {rec['edge_c']:.1f}¢")
        mo = rec.get("mo_c") or {}
        if mo:
            extra.append("цена стороны после исполнения: " + ", ".join(f"за {h} с {_cents(v)}" for h, v in sorted(mo.items(), key=lambda kv: int(kv[0]))))
        if extra:
            out.append(" · ".join(extra) + (" (минус = против нас)" if mo else ""))
    o = rec.get("open") or {}
    out += ["", "<b>Сейчас</b>"]
    out.append((f"в позиции окон {o['windows']}: Up {o.get('up', 0):g} · Down {o.get('dn', 0):g} · худший случай {money(-(o.get('worst') or 0))}"
                if o.get("windows") else "позиций нет") + f" · заявок на бирже {o.get('bids', 0)}")
    cs = rec.get("cancels") or {}
    parts = [f"{ru} {cs[k]}" for k, ru in MAKER_CANCELS_RU if cs.get(k)]
    if parts:
        out += ["", f"<b>Заявок снято или переставлено</b> {sum(cs.values())}: " + " · ".join(parts)]
    if live:
        lat, b = rec.get("lat") or {}, rec.get("broker") or {}
        calls = [f"{name} {x['med']:.0f} мс (p95 {x['p95']:.0f})"
                 for name, key in (("поставить", "place"), ("снять", "cancel"), ("связь", "ping"))
                 if (x := lat.get(key)) and x.get("n")]
        bad = []
        if b.get("cancel_late"):
            bad.append(f"не успели снять {b['cancel_late']}")
        if b.get("rejected"):
            bad.append(f"отказов биржи {b['rejected']}")
        if b.get("failed"):
            bad.append(f"⚠️ сделок не прошло {b['failed']}")
        if rec.get("lag_over_100ms"):
            bad.append(f"пауз цикла >0.1 с {rec['lag_over_100ms']}")
        if rec.get("balance") is not None:
            bad.append(f"кошелёк {rec['balance']:.2f}$")
        http = [f"{name} {x['med']:.0f} мс" for name, key in (("заявка", "http_place"), ("снятие", "http_cancel"))
                if (x := lat.get(key)) and x.get("n")]
        if calls or bad:
            out += ["", "<b>Связь</b> · " + " · ".join(calls)] if calls else ["", "<b>Связь</b>"]
            if http:                           # reports/102: the SDK's own HTTP time; the rest of "поставить" / "снять" is our code
                out.append("из них сам запрос к бирже: " + " · ".join(http))
            if bad:
                out.append(" · ".join(bad))
        out += ["", "<i>Весь итог с первого запуска на реальные деньги: /makerall</i>"]
    return "\n".join(out)


def format_maker(unit="pmbot-maker-live"):
    """/maker: the newest periodic report of the live maker test, how old it is and whether the maker runs; then the paper makers'
    newest hourly reports (reports/96)."""
    journal = ops.bot_paths(unit)[0]
    rec = ops.last_event(journal, "mm_report") if journal else None
    state, _ = ops.unit_state(unit)
    name = label(unit, False)
    state_ru = ops.STATE_RU.get(state, esc(state))
    start = "" if state in RUNNING else f"\nЗапуск: /restart {unit}"
    if rec is None:
        live = (f"{name}: {state_ru}. Отчётов в журнале ещё нет: первый приходит в :00 или :30 UTC, не раньше чем через "
                f"10 минут после запуска.{start}")
    else:
        head = "" if state == "active" else f"{name}: {state_ru}{start}\n\n"
        live = (head + maker_report(rec, unit)
                + f"\n\n<i>Это отчёт {ops.fmt_age(rec['t'])} назад; новые приходят сами в :00 и :30 UTC.</i>")
    paper = format_maker_paper(max_age_s=7200)
    return live + ("\n\n" + paper if paper else "")


# The paper makers (reports/96): their hourly `mm_report` records come as ONE Telegram message from the control bot (scripts/tg_bot.py,
# a couple of minutes past the hour), not one message per bot.
PAPER_MAKERS = ("pmbot-maker-v2", "pmbot-maker-v2f", "pmbot-maker-v2h", "pmbot-maker-v3", "pmbot-maker-v3h", "pmbot-maker-v4", "pmbot-maker-v5",
                "pmbot-maker-v6", "pmbot-maker-v7", "pmbot-maker-v7e", "pmbot-maker-v7f", "pmbot-maker-v8")


def maker_paper_line(rec, unit):
    """One line of a paper maker's report: closed windows, fills against bids, the 30 s markout, the day."""
    name = BOTS.get(unit, ("", unit, ""))[1]
    closed, q, n = rec.get("closed", 0), rec.get("quotes", 0), rec.get("fills", 0)
    parts = [f"окон с позицией {closed}" + (f" (+{rec.get('won', 0)}/−{rec.get('lost', 0)}) {money(rec.get('pnl'), True)}" if closed else ""),
             f"исполнений {n} из {q} заявок"]
    mo = (rec.get("mo_c") or {}).get("30")
    if n and mo is not None:
        parts.append(f"цена через 30 с {_cents(mo)}")
    parts.append(f"сегодня {money(rec.get('day'))}")
    return f"🏦 <b>{esc(name)}</b>: " + " · ".join(parts)


def format_maker_paper(units=PAPER_MAKERS, max_age_s=900, now=None):
    """ONE message for the newest reports of the running paper makers (only reports younger than max_age_s), or None."""
    now = now or time.time()
    lines, t0s, t1s = [], [], []
    for u in units:
        if ops.unit_state(u)[0] not in RUNNING:
            continue
        journal = ops.bot_paths(u)[0]
        rec = ops.last_event(journal, "mm_report") if journal else None
        if not rec or now - float(rec.get("t") or 0) > max_age_s:
            continue
        lines.append(maker_paper_line(rec, u))
        t0s.append(float(rec.get("t0") or rec["t"]))
        t1s.append(float(rec.get("t1") or rec["t"]))
    if not lines:
        return None
    t0, t1 = min(t0s), max(t1s)
    return "\n".join([f"📄 <b>Мейкеры на бумаге</b> · за {round((t1 - t0) / 60)} мин ({hhmm(t0)}–{hhmm(t1)} UTC), без денег"] + lines
                     + ["<i>v2 = правило бывшего живого теста на простой бумаге; v2 честный = оно же на честной бумаге (биржа отвечает "
                        "так же медленно, как вживую, отчёт 110); v7 = лесенка из трёх стоящих заявок (отчёт 112); v8 = v7 + заявки только "
                        "при разрыве справедливой цены и стакана от 4 ц + защита от опоздавшей ленты (отчёт 117). Подробно: /maker</i>"])


# ---------------------------------------------------------------- the live maker since its first real-money launch (reports/102)
MONTHS_RU = ("янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек")


def _stamp(ts):
    """'26 ноя 14:17' (UTC)."""
    d = datetime.fromtimestamp(ts, timezone.utc)
    return f"{d.day} {MONTHS_RU[d.month - 1]} {d:%H:%M}"


def _day_ru(day):
    """'2026-11-26' -> '26 ноя'."""
    d = datetime.strptime(day, "%Y-%m-%d")
    return f"{d.day} {MONTHS_RU[d.month - 1]}"


def _dur(hours):
    m = int(round(hours * 60))
    if m < 60:
        return f"{m} мин"
    if m < 48 * 60:
        return f"{m // 60} ч {m % 60:02d} мин"
    return f"{m // 1440} дн. {m % 1440 // 60} ч"


def _ms(x):
    return f"{x['med']:.0f} мс (p95 {x['p95']:.0f})"


def format_maker_since(unit="pmbot-maker-live", data=None, now=None):
    """/makerall (reports/102): the live maker's whole story since its first real-money launch, from its journals: the money by launch
    and by day, what the orders did, how fast the exchange answered, the paper twin on the same windows and how far the test is from
    its verdict. `data` = pmbot.makerstats.build(); the 30-minute report (`maker_report`) is one interval, this is the sum."""
    now = now or time.time()
    d = data if data is not None else makerstats.build(unit, now=now)
    if not d:
        return f"{label(unit, False)} 💰 · журнала мейкера ещё нет, считать нечего."
    tot, launches = d["total"], d["launches"]
    last = launches[-1]
    state, _ = ops.unit_state(unit)
    rep = d.get("last")
    fresh = rep is not None and now - float(rep.get("t") or 0) < 7200
    if state == "active":
        where = MAKER_STATE_RU.get(rep.get("state"), "⚠️ " + esc(rep.get("state"))) if fresh else ops.STATE_RU["active"]
    else:
        where = ops.STATE_RU.get(state, esc(state)) + f" · запуск: /restart {unit}"
    cfg = ops.unit_config(unit)
    conf = ops.load_toml(cfg) if cfg else {}
    day_limit = (conf.get("risk") or {}).get("daily_loss_limit")
    out = ["🏦 <b>Мейкер · реальные деньги · с самого начала</b>",
           f"с {_stamp(d['first_t'])} UTC · сейчас {where}"]
    lim = limits(unit)
    if lim:
        out.append(f"лимиты: {lim}")

    flat = tot["windows"] - tot["won"] - tot["lost"]
    out += ["", "<b>Итог за всё время</b>",
            f"{dot(tot['pnl'])} <b>{money(tot['pnl'])}</b> · окон {tot['windows']} (+{tot['won']}/−{tot['lost']}"
            + (f", ровно 0: {flat}" if flat else "") + ")"]
    if tot["windows"]:
        out.append(f"лучшее окно {money(tot['best'])} · худшее {money(tot['worst'])}")
    if fresh and (rep.get("open") or {}).get("windows"):
        o = rep["open"]
        out.append(f"сейчас в позиции окон {o['windows']}: Up {o.get('up', 0):g} · Down {o.get('dn', 0):g} · худший случай "
                   f"{money(-(o.get('worst') or 0))}")
    wallet = ops.wallet_line()
    if wallet:
        out.append(wallet)

    out += ["", "<b>По запускам</b> (тест = один запуск на реальные деньги)"]
    for l in launches:
        running = l is last and state in RUNNING
        rules = " → ".join(l["rules"])
        out.append(f"<b>тест {l['n']}</b> · с {_stamp(l['t0'])} · {'идёт' if running else 'работал'} {_dur(l['hours'])}"
                   + (f" · правило {rules}" if rules else ""))
        row = f"{dot(l['pnl'])} {money(l['pnl'], True)} · окон {l['windows']} (+{l['won']}/−{l['lost']})"
        if l["per_share_c"] is not None:
            row += f" · {_cents(l['per_share_c'])} на акцию"
        stops = [k for k in l["kills"] if "daily loss" in str(k["reason"])]
        if stops:
            row += f" · ⛔ дневной стоп {_stamp(stops[-1]['t'])}"
        out.append(row)

    out += ["", "<b>По дням (UTC)</b>"]
    for day, n, pnl in d["days"][-7:]:
        tail = ""
        if day == d["today"]:
            tail = " ← сегодня" + (f" (стоп при −{day_limit:g}$)" if day_limit else "")
        out.append(f"{_day_ru(day)}  {money(pnl)} · окон {n}{tail}")
    if d["today"] not in {x[0] for x in d["days"]}:
        out.append(f"{_day_ru(d['today'])}  закрытых окон пока нет" + (f" (стоп при −{day_limit:g}$)" if day_limit else ""))

    l = last
    out += ["", f"<b>Тест {l['n']} подробно</b>"]
    if l["orders"]:
        out.append(f"заявок поставлено {l['orders']} → исполнено {l['filled_orders']} ({100 * l['filled_orders'] / l['orders']:.1f}%)")
    if l["fills"]:
        out.append(f"куплено {l['shares']:g} акций по {l['avg_price']:.2f} на {l['notional']:.2f}$ (исполнений {l['fills']})")
    if l["windows"]:
        out.append(f"окон с парой Up+Down {l['paired']} из {l['windows']} · акций в паре {l['paired_shares']:.0f}, без пары "
                   f"{l['unpaired_shares']:.0f}")
        out.append(f"итог на 1 акцию: {_cents(l['per_share_c'])} ({money(l['pnl'])} на {l['shares']:g} акций)")
    else:
        out.append("закрытых окон с позицией пока нет")
    mo = l["markout_c"]
    if mo:
        out.append("цена стороны после покупки (минус = против нас): " + ", ".join(f"через {h} с {_cents(v)}" for h, v in mo.items()))
    if l["rejected"]:
        out.append("отказы биржи: " + ", ".join(f"{esc(k)} {v}" for k, v in sorted(l["rejected"].items())))

    speed = [f"{name} {_ms(l[key])}" for name, key in (("поставить", "place_ms"), ("снять", "cancel_ms")) if l.get(key)]
    rm = l["reported_ms"]
    if rm.get("ping"):
        speed.append(f"связь {rm['ping']['med']:.0f} мс")
    if speed:
        out += ["", f"<b>Скорость биржи</b> (тест {l['n']}, медиана и p95 за всё время)", " · ".join(speed)]
        http = [f"{name} {rm[key]['med']:.0f} мс" for name, key in (("заявка", "http_place"), ("снятие", "http_cancel")) if rm.get(key)]
        if http:
            out.append("из них сам запрос к бирже: " + " · ".join(http) + " (остальное — наш код)")
        if l["cancel_calls"]:
            out.append(f"не успели снять {l['cancel_late']} из {l['cancel_calls']} раз: заявку уже исполнили")
        prev = [x for x in launches[:-1] if x.get("place_ms")]
        if prev:
            p = prev[-1]
            out.append(f"в тесте {p['n']} было: поставить {p['place_ms']['med']:.0f} мс"
                       + (f" · снять {p['cancel_ms']['med']:.0f} мс" if p.get("cancel_ms") else ""))

    tw = d.get("twin")
    if tw:
        out += ["", f"<b>Бумажный близнец</b> (то же правило без денег) за время теста {l['n']}",
                f"окон {tw['windows']} (+{tw['won']}/−{tw['lost']}) · {money(tw['pnl'])}"]
        if tw["common"]:
            out.append(f"в одних и тех же {tw['common']} окнах: живой {money(tw['live'])}, бумага {money(tw['paper'])}")

    g = d["gate"]
    out += ["", "<b>Что это значит</b>"]
    row = f"окон {g['have']} из ~{g['need']} нужных для вывода ({100 * g['have'] / g['need']:.0f}%)"
    if g.get("eta_days") is not None:
        row += f" · темп {g['rate_per_h']:.1f} окна в час, пока котирует; ещё ~{g['eta_days']:.1f} дня"
    out.append(row)
    if l["windows"] >= 2:
        out.append(f"одно окно дало от {money(l['worst'])} до {money(l['best'])}: на малом числе окон это шум, не результат")
    stops = [k for k in l["kills"] if "daily loss" in str(k["reason"])]
    out.append(f"дневных стопов в тесте {l['n']}: {len(stops)}" + (f" (стоп при −{day_limit:g}$)" if day_limit else ""))
    out.append(f"остановим тест, если на ~{g['need']} окнах итог на акцию ниже нуля при плюсовой бумаге или дневной стоп сработает два дня подряд")
    out += ["", "<i>Окно = один 5-минутный рынок BTC. Результат окна = 1$ за каждую акцию выигравшей стороны минус цена всех купленных "
                "акций (комиссии у мейкера нет). Правило «старое» = заявки на обе стороны вровень, v2 = фаворит ближе к цене, аутсайдер "
                "дальше, с фильтром по движению Binance.</i>"]
    return "\n".join(out)


def group_of(unit, mode):
    if mode == "live":
        return "live"
    return "twin" if unit in TWINS else "lab"
LINE = "━━━━━━━━━━━━━━━"


def esc(x):
    return html.escape(str(x), quote=False)


def label(unit, full=True):
    icon, letter, name = BOTS.get(unit, ("•", unit, ""))
    return f"{icon} <b>{letter}</b>" + (f" · {esc(name)}" if full and name else "")


def money(x, bold=False):
    if x is None:
        return "—"
    s = f"{x:+.2f}$".replace("-", "−")
    return f"<b>{s}</b>" if bold else s


def dot(x):
    if x is None or abs(x) < 0.005:
        return "⚪"
    return "🟢" if x > 0 else "🔴"


def squares(values):
    """Last days as coloured squares: 🟩 plus, 🟥 minus, ⬜ zero."""
    return "".join("🟩" if v > 0.005 else "🟥" if v < -0.005 else "⬜" for v in values)


def hhmm(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%H:%M")


def _level(x):
    v = float(x)
    return f"{v:,.0f}".replace(",", " ") if v >= 1000 and v == int(v) else f"{v:g}"


def is_yes_no(key):
    """The daily 12:00 New York markets: 'btc@95000-<start>' (above K) and 'btc#94000_96000-<start>' (range): the sides are Yes / No."""
    return "@" in str(key) or "#" in str(key)


def side_name(key, side):
    """U / D or Up / Down of the journal as the market calls its outcomes."""
    up = {"U": "Up", "D": "Down"}.get(side, side)
    return {"Up": "Да", "Down": "Нет"}.get(up, up) if is_yes_no(key) else up


def _day_market_name(asset, end):
    """'btc@95000' -> 'BTC выше 95 000 · 24.12 17:00' (the time of the close that decides it)."""
    when = datetime.fromtimestamp(end, timezone.utc).strftime("%d.%m %H:%M")
    if "@" in asset:
        a, k = asset.split("@", 1)
        return f"{esc(a.upper())} выше {_level(k)} · {when}"
    a, span = asset.split("#", 1)
    lo, hi = span.split("_", 1)
    if float(lo) <= 0:
        text = f"ниже {_level(hi)}"
    elif hi == "inf":
        text = f"от {_level(lo)}"
    else:
        text = f"{_level(lo)}–{_level(hi)}"
    return f"{esc(a.upper())} {text} · {when}"


def window_name(key, length_s=300):
    """'btc-1793988600' -> 'BTC 18:10–18:15'."""
    try:
        asset, start = str(key).rsplit("-", 1)
        start = int(start)
        if start < 1_000_000_000:
            raise ValueError
    except ValueError:
        return esc(key)
    if is_yes_no(asset):
        try:
            return _day_market_name(asset, start + 86400)
        except ValueError:
            return esc(key)
    if length_s >= 86400:
        def stamp(t):
            return datetime.fromtimestamp(t, timezone.utc).strftime("%d.%m %H:%M")
        return f"{esc(asset.upper())} {stamp(start)}–{stamp(start + length_s)}"
    return f"{esc(asset.upper())} {hhmm(start)}–{hhmm(start + length_s)}"


def _window_length(unit, rec):
    # The event wins for old runs whose configuration has since changed.
    duration = rec.get("duration")
    if duration in (300, 900, 3600, 14400, 86400):
        return int(duration)
    if unit:
        path = ops.unit_config(unit)
        if path:
            duration = (ops.load_toml(path).get("lock") or {}).get("duration")
            if duration in (300, 900, 3600, 14400, 86400):
                return int(duration)
        if unit.startswith("pmbot-hourly"):
            return 3600
    return 300


def _quantity(n):
    return f"{n:.4f}".rstrip("0").rstrip(".")


def unit_for_config(config_path):
    """Which deploy/<unit>.service runs this config (to label a trading bot's own alerts)."""
    want = os.path.normpath(str(config_path or ""))
    for unit in ops.BOT_UNITS + ops.REWARD_UNITS + ops.REWARD_LIVE_UNITS:
        cfg = ops.unit_config(unit)
        if cfg and os.path.normpath(cfg) == want:
            return unit
    return None


# ---------------------------------------------------------------- alerts from the trading bots
KILL_RU = [("daily loss guard", "дневной стоп после убытка на уменьшенной заявке"),
           ("daily loss limit", "достигнут дневной лимит убытка"), ("kill file", "создан файл STOP (/stop)"),
           ("broker: max_orders_hour", "слишком много заявок за час (защита от зацикливания)"),
           ("broker:", "биржа отказала в доступе (401/403)")]
ERROR_RU = {
    "budget_error": "не удалось сверить дневной остаток по всем торговым стратегиям",
    "order_rejected": "биржа отклонила заявку",
    "cancel_failed": "не получилось снять заявку",
    "api_error": "ошибка API биржи (пауза в котировании на несколько секунд)",
    "line_down": "биржа отвечает с перебоями уже больше 20 секунд, бот сам пробует снова",
    "reset_failed": "не получилось снять все заявки после ошибки (повторяю)",
    "broker_fatal": "⛔ биржа отказала в доступе (401/403): бот остановлен",
    "heartbeat_error": "нет связи с биржей: heartbeat не проходит (котирование на паузе; без heartbeat биржа сама снимает наши заявки через 10 с)",
    "user_stream_error": "оборвался поток исполнений",
    "settle_timeout": "окно не рассчиталось за 30 мин",
    "order_failed": "заявка: биржа не ответила или ответила ошибкой, исход неизвестен (в этом окне больше не торгую)",
    "order_pending": "заявка принята, но ещё не исполнена (в этом окне больше не торгую, проверьте кошелёк)",
    "mm_live_error": "мейкер: ошибка при работе с заявками (подробности ниже)",
    "fill_failed": "мейкер: сделка не прошла на блокчейне, исполнение снято со счёта",
}


EXCESS_WHY_RU = {      # lock_excess_done.why (reports/133)
    "window_end": "окно закончилось",
    "timeout": "за 30 с продать не вышло",
    "kill_file": "есть файл STOP (/stop): заявок нет",
    "error": "биржа не ответила, исход неизвестен (проверьте кошелёк)",
    "no_allowance": "у кошелька нет разрешения бирже на продажу акций (одобрить вручную)",
    "settled": "окно уже рассчитано",
}
EXCESS_LAST_RU = {     # the exchange's last answer before the sale gave up
    "not_enough_balance": "акции ещё не дошли до кошелька: покупка проходила в блокчейне",
    "fak_not_filled": "покупателей по цене не ниже порога не было",
}


def _who(unit, prefix):
    return label(unit, False) if unit else f"<b>{esc(prefix)}</b>"      # the short name: the description made alerts 5 lines long


def event_message(kind, rec, unit=None, prefix="pmbot", mode="paper", per_window=False):
    """Text for one journal event, or None if this event should not be sent."""
    who = _who(unit, prefix)
    live = mode == "live" or rec.get("mode") == "live"
    length = _window_length(unit, rec) if rec.get("key") else 300
    if kind == "mm_report":
        return maker_report(rec, unit or "pmbot-maker-live")
    if kind == "probe":                       # reports/119: the latency probe's own lines (a session starts / ends, a fill)
        return f"⏱ {who}: {esc(str(rec.get('text') or ''))}"
    if kind == "settle":
        if not (live or per_window):
            return None                       # paper windows go into the hourly digest instead of 30 messages/hour
        pnl = rec.get("pnl", 0) or 0
        if rec.get("how") and rec.get("text"):                        # reports/174: a purchase of "Ловушки" is over, sold or resolved
            return (f"{'✅' if pnl > 0 else '❌' if pnl < 0 else '➖'} {label(unit, False) if unit else who}\n{esc(str(rec['text']))}\n"
                    f"Итог: {money(pnl, True)}" + (" 💰" if live else " (paper)"))
        win = side_name(rec.get("key"), rec.get("winner"))
        if is_yes_no(rec.get("key")) and "up" in rec:                 # one side per market: name the one that was bought
            pos = " · ".join(f"{n} {_quantity(rec.get(k, 0))}" for n, k in (("Да", "up"), ("Нет", "down")) if rec.get(k)) or "—"
        elif "up" in rec:
            pos = f"Up {_quantity(rec.get('up', 0))} · Down {_quantity(rec.get('down', 0))}"
        else:
            pos = f"{esc({'U': 'Up', 'D': 'Down'}.get(rec.get('side'), rec.get('side')))} {rec.get('shares', 0):.0f}"
        detail = ""
        if live and rec.get("market_pnl") is not None:
            detail += f"\nПо ставке рынка ≈ {money(rec['market_pnl'], True)}. Выше учёт для стопов."
        for cut in rec.get("budget_cuts", []):
            detail += f"\nЛимит уменьшил заявку с {cut['requested']:g} до {cut['sent']:g} акций."
        return (f"{'✅' if pnl > 0 else '❌' if pnl < 0 else '➖'} {label(unit, False) if unit else who} · "
                f"{window_name(rec.get('key'), length)} → <b>{esc(win)}</b>\n"
                f"{pos} · вложено {rec.get('cost', 0):.2f}$\n"
                f"Итог: {money(pnl, True)}" + (" 💰" if live else " (paper)") + detail)
    if kind == "start":
        cfg = ops.unit_config(unit) if unit else None
        m = rec.get("mode", mode)
        price = ""
        if rec.get("feed") == "pyth":               # reports/159: which price it decides on, and why it is silent at first
            most = ((rec.get("config") or {}).get("execution") or {}).get("pyth_max_shares") or 0
            price = "\nцены: Pyth с поправкой под Chainlink" + (f", до {most:g} {_shares_word(most)} на сделку" if most else "")
            if rec.get("cold"):
                price += "\nпервые ~15 минут не торгует: подстраивает цену"
        elif rec.get("feed") == "polybolt" and rec.get("key_set") is False:
            price = "\n🙈 ждёт ключ Chainlink, пока не торгует"
        return (f"▶️ {who} запущен\n"
                f"режим: {'<b>LIVE 💰 реальные деньги</b>' if m == 'live' else 'paper (без денег)'}" + price
                + (f"\nконфиг: <code>{esc(cfg)}</code>" if cfg else ""))
    if kind == "kill":
        reason = str(rec.get("reason", ""))
        ru = next((r for k, r in KILL_RU if k in reason), reason)
        if "kill file" in reason:
            how = "Вернуть: /resume"
        elif "награды" in reason:
            how = "Котировки включатся сами в 00:00 UTC, /resume не нужен."
        elif "daily loss" in reason and (mode == "live" or rec.get("mode") == "live"):
            # 22 Nov: "(тогда /resume)" here led to a /resume that started four old paper bots and not this one (reports/83 s. 15)
            if rec.get("resume"):                # reports/134: since 13 Dec the live lock units wait for 00:00 UTC by themselves
                how = "Живой бот включится сам в 00:00 UTC, ничего делать не нужно."
            else:
                streak = rec.get("streak") or 0
                first = (f"Стоп {streak}-й день подряд: живой бот сам не включится." if streak >= 2 else
                         "Живой бот сам не включится.")
                how = (f"{first} Запуск — на следующий день: /restart {esc(unit)}" if unit else
                       f"{first} На следующий день — /restart.")
        elif "daily loss" in reason:
            how = "Бумажный бот продолжит сам в 00:00 UTC, ничего делать не нужно."
        else:
            how = "Посмотреть: /status, /log"
        return f"⛔ {who} — <b>торговля остановлена</b>\nПричина: {esc(ru)}\nВсе заявки сняты. {how}"
    if kind == "pause":
        until = rec.get("until")
        return (f"⏸ {who} — пауза" + (f" до <b>{hhmm(until)} UTC</b>" if until else "") + "\n"
                f"{rec.get('losing_streak', '?')} убыточных окон подряд. Это защита: заявки сняты, "
                "бот продолжит сам.")
    if kind == "final":
        unres = rec.get("unresolved", 0)
        return (f"🏁 {who} — итог запуска: {money(rec.get('pnl'), True)}"
                + (f" (ребейты {rec.get('rebates', 0):.2f}$)" if rec.get("rebates") else "")
                + (f"\n⚠️ не рассчитано окон: {unres}" if unres else ""))
    if kind == "heartbeat_ok":                # reports/104: the all-clear after an alarmed heartbeat streak
        return f"✅ {who}: связь с биржей восстановилась (не проходило {rec.get('after', '?')} heartbeat подряд), котирование продолжается"
    if kind in ERROR_RU:
        details = {k: v for k, v in rec.items() if k not in ("t", "type", "mode", "token")}
        where = window_name(details.pop("key"), length) if "key" in details else ""
        body = ", ".join(f"{k}={v}" for k, v in details.items())[:400]
        return f"⚠️ {who}: {ERROR_RU[kind]}" + (f" ({where})" if where else "") + (f"\n<code>{esc(body)}</code>" if body else "")
    if kind == "lock_hedge":                  # reports/64: the insurance on a reversal of the lock bot
        side = {"U": "Up", "D": "Down"}.get(rec.get("side"), rec.get("side"))
        return (f"🛡 {label(unit, False) if unit else who} · {window_name(rec.get('key'), length)}: страховка — модель развернулась "
                f"({100 * (rec.get('p') or 0):.0f}% за {esc(side)}), куплено {esc(side)} {rec.get('shares', 0):.0f} по "
                f"{rec.get('price', 0):.2f}\nИтог окна теперь {money(rec.get('worst'), True)}"
                + (f" … {money(rec.get('best'), True)}" if abs((rec.get("best") or 0) - (rec.get("worst") or 0)) > 0.05 else "")
                + (" 💰" if live else " (paper)"))
    if kind == "capital_stop" and unit in OWN_BUDGET_UNITS:          # reports/162: the test money of this one unit is spent
        base = "потерял" if rec.get("basis") == "start" else "ушёл ниже своего лучшего итога дня на"
        return (f"🛑 {who}: <b>деньги теста закончились</b>\n"
                f"Бот {base} {rec.get('drawdown', 0):.2f}$ (лимит −{rec.get('limit', 0):g}$, "
                f"с {esc(rec.get('since', ''))}) и больше не покупает: ни в 00:00 UTC, ни после перезапуска. Открытые позиции доживают "
                f"как обычно. Остальных ботов это не касается. Продолжать или нет — решает владелец.")
    if kind == "nr_off":                      # reports/162: the wallet never let the exchange's second contract take its dollars
        return (f"⚠️ {who}: рынки «цена в диапазоне» выключены\nКошелёк ещё не разрешал бирже этот вид рынков, поэтому бот торгует только "
                f"«цена выше порога». Денег это не стоит, просто сделок будет меньше. Разрешение даётся один раз на сайте Polymarket.")
    if kind == "capital_stop":                # reports/154: the shared drawdown limit, once for the whole fleet
        return (f"🛑 <b>Сработал лимит просадки −{rec.get('limit', 0):g}$</b>\n"
                f"Живые боты вместе ушли на {rec.get('drawdown', 0):.2f}$ ниже лучшего итога дня (с {esc(rec.get('since', ''))}). "
                f"Все живые боты больше не покупают: ни в 00:00 UTC, ни после перезапуска. Открытые позиции доживают как обычно.\n"
                f"Первым это увидел {who}. Включить снова можно только правкой лимита в конфигах — решает владелец.")
    if kind == "cl_blind" and rec.get("feed") == "pyth":       # reports/159: the bots trade on Pyth prices moved onto Chainlink's scale
        age = rec.get("age_s") or 0
        why = {True: "Свежие котировки Pyth не поступают.",
               False: "Котировки Pyth поступают. Проверьте поправку к цене Chainlink и публикацию страйков в Gamma."
               }.get(rec.get("raw_stale"), "Проверьте поток Pyth и поправку к цене Chainlink.")
        return (f"🙈 <b>Нет цены для решений</b> уже {f'{age / 60:.0f} мин' if age >= 600 else f'{age:g} с'}\n"
                f"{why} Без цены бот не покупает, открытые позиции доживают как обычно.")
    if kind == "cl_back" and rec.get("feed") == "pyth":
        return f"👀 Цены снова идут (не было ~{(rec.get('after_s') or 0) / 60:.0f} мин). Бот работает по ценам Pyth с поправкой."
    if kind == "cl_blind":                    # reports/158: no Chainlink prints, so no live bot can decide
        why = ("Ключ Chainlink не задан: с 21 декабря Polymarket отдаёт эти цены только по ключу (reports/158). Нужен ключ в "
               "PMBOT_CHAINLINK_API_KEY на сервере." if not rec.get("key_set") else
               "Ключ Chainlink задан: значит, сбой у Polymarket (PolyBolt) или сети.")
        return (f"🙈 <b>Боты не видят цену Chainlink</b> уже {rec.get('age_s', '?')} с\n"
                f"Без этой цены боты не видят, кто выигрывает, поэтому ни один живой бот не покупает. Открытые позиции доживают как обычно.\n{why}")
    if kind == "cl_back":                     # reports/158
        mins = (rec.get("after_s") or 0) / 60
        return f"👀 Цены Chainlink снова идут (не было ~{mins:.0f} мин). Боты торгуют по своим правилам."
    if kind == "peer_stop" and unit in OWN_BUDGET_UNITS:             # reports/162: its own day limit, no peers
        return (f"🧯 {who}: дневной предохранитель теста\n"
                f"За сегодня {money(rec.get('wallet_day'), True)} (лимит −{rec.get('limit', 0):.0f}$). Новых входов нет до 00:00 UTC, "
                f"открытые позиции доживают как обычно. Остальных ботов это не касается.")
    if kind == "peer_stop":                   # reports/137: the shared day fuse of the real-money lock units
        cut = ("После уменьшения заявки сохранили остановку, которая сработала бы при исходном объёме. "
               if rec.get("budget_cut") else "")
        return (f"🧯 {who}: общий дневной предохранитель\n"
                f"{cut}"
                f"Живые боты вместе за сегодня: {money(rec.get('wallet_day'), True)} (лимит −{rec.get('limit', 0):.0f}$). "
                f"Этот бот новых входов не делает до 00:00 UTC, открытые позиции доживают как обычно. "
                f"Включится сам, ничего делать не нужно.")
    if kind == "lock_excess_done":            # reports/133: the dollar-budget FAK bought more shares than planned, the excess is sold
        side = {"U": "Up", "D": "Down"}.get(rec.get("side"), rec.get("side"))
        sold, left = rec.get("sold") or 0, rec.get("left") or 0
        text = (f"✂️ {label(unit, False) if unit else who} · {window_name(rec.get('key'), length)}: цена упала, пока шла заявка, "
                f"и покупка «на сумму» взяла на {rec.get('extra', 0):.0f} акций {esc(side)} больше плана (по {rec.get('buy_price') or 0:.2f})")
        if sold:
            text += f"\nЛишние проданы: {sold:.0f} по {rec.get('price') or 0:.2f}"
        if left >= 1 and rec.get("why") != "sold":
            text += f"\nНе продано {left:.0f}: {esc(EXCESS_WHY_RU.get(rec.get('why'), EXCESS_LAST_RU.get(rec.get('last'), rec.get('why'))))}"
            if rec.get("why") in ("timeout", "window_end") and rec.get("last") in EXCESS_LAST_RU:
                text += f" ({esc(EXCESS_LAST_RU[rec['last']])})"
        return text + (" 💰" if live else " (paper)")
    if kind.startswith("rlive"):
        who = label(unit, False) if unit else who   # the short name: these messages are long enough
    if kind == "rlive_market":                # the live test of the rewards rule picked its market (reports/68)
        return (f"{who}: тест начался 💰\nРынок: <b>{esc(rec.get('question'))}</b>\n"
                f"Пул {rec.get('rate', 0):.0f}$ в день · {'в зоне наград мы одни' if rec.get('empty') else 'в зоне есть другие мейкеры'}\n"
                f"Ставлю две заявки по {rec.get('size', 0):.0f} акций, всего ≈{rec.get('capital', 0):.0f}$, на {rec.get('minutes', 0):.0f} мин.\n"
                f"При первом исполнении тест остановится. Цифры: /rlive")
    if kind == "rlive_no_market":
        return (f"{who}: подходящего рынка сейчас нет (вид «{esc(rec.get('test_kind'))}», просмотрено {rec.get('looked_at', 0)}). "
                f"Заявок не было. Запустить ещё раз позже: /restart pmbot-rewards-live")
    if kind == "rlive_fill":
        return (f"{who}: <b>заявку исполнили</b> 💰\n{esc(rec.get('question'))}\n"
                f"Куплено «{'Да' if rec.get('side') == 'Y' else 'Нет'}» {rec.get('size', 0):.0f} по {rec.get('price', 0):.2f} "
                f"= {rec.get('size', 0) * rec.get('price', 0):.2f}$\nТест остановлен, заявки сняты. Акции остались в кошельке.")
    if kind == "rlive_done":
        return rewards_live_done(rec, who)
    if kind == "geoblock_ok":
        return f"🌍 {who}: гео-проверка пройдена ({esc(rec.get('country'))} {esc(rec.get('region') or '')})".rstrip()
    if kind == "balance":
        return f"💵 {who}: баланс кошелька <b>{rec.get('pusd', 0):.2f}$</b>"
    if kind == "existing_position":
        return (f"📦 {who}: на кошельке уже есть позиция {window_name(rec.get('key'), length)} "
                f"{esc(rec.get('side'))} {rec.get('shares', 0):.0f} @ {rec.get('avg_price', 0):.2f} — учтена в лимитах")
    return None


# ---------------------------------------------------------------- period statistics
def _settles(unit, t0, t1=None):
    journal = ops.bot_paths(unit)[0]
    if not journal:
        return [], []
    ev = [e for e in ops.events_since(journal, t0) if t1 is None or e["t"] < t1]
    return [e for e in ev if e["type"] == "settle"], [e for e in ev if e["type"] == "fill"]


def _stats(settles):
    pnls = [e.get("pnl", 0) or 0 for e in settles]
    return {"n": len(pnls), "pnl": sum(pnls), "wins": sum(p > 0 for p in pnls), "losses": sum(p < 0 for p in pnls),
            "best": max(pnls) if pnls else None, "worst": min(pnls) if pnls else None}


def _by_day(unit):
    return ops.risk_state(ops.bot_paths(unit)[1]).get("realized_by_day", {})


def pairs_block(day):
    rows = []
    for var, ctl in PAIRS:
        bv, bc = _by_day(var), _by_day(ctl)
        if day not in bv or day not in bc:      # compare only days both bots traded
            continue
        d = bv.get(day, 0.0) - bc.get(day, 0.0)
        verdict = "строгий лучше" if d > 0.005 else "строгий хуже" if d < -0.005 else "поровну"
        rows.append(f"{label(var, False)} vs {label(ctl, False)}: {money(d)} — {verdict}")
    if not rows:
        return ""
    return "⚖️ <b>Строгий фильтр против контроля</b> (за сегодня)\n" + "\n".join(rows)


@ops.unit_snapshot(with_age=False)
def format_digest(since, hours=6):
    """The 6-hourly digest (reports/88): the period's result of the running bots, real money apart from the tests. A live unit
    stopped during the period is still listed when it closed windows in it (real money is never left out)."""
    live, paper = [], []
    today = ops.today_utc()
    day_live = 0.0
    for u in ops.BOT_UNITS:
        state = ops.unit_state(u)[0]
        mode = ops.bot_paths(u)[2]
        settles, _ = _settles(u, since)
        if mode == "live":
            day_live += _by_day(u).get(today, 0.0)
        if state not in RUNNING and not (mode == "live" and settles):
            continue
        (live if mode == "live" else paper).append((u, state, _stats(settles)))
    rewards = [u for u in ops.REWARD_UNITS if ops.unit_state(u)[0] in RUNNING]
    if not live and not paper and not rewards:
        return None
    now = time.time()
    lines = [f"🕐 <b>Сводка {hhmm(since)}–{hhmm(now)} UTC</b>"]

    def row(u, state, s):
        icon, name, _ = BOTS.get(u, ("•", u, ""))
        if s["n"]:
            text = f"{icon} {esc(name)}: {dot(s['pnl'])} {money(s['pnl'], True)} · окон {s['n']} (✅{s['wins']} ❌{s['losses']})"
        else:
            text = f"{icon} {esc(name)}: ⚪ сделок не было"
        if state not in ("active", "activating"):
            text += f" · {'⏹ остановлен' if state == 'inactive' else ops.STATE_RU.get(state, esc(state))}"
        return text

    if live:
        tot = sum(s["pnl"] for _, _, s in live)
        lines += ["", f"💰 <b>Реальные деньги</b>: {money(tot, True)} за {hours:g} ч · сегодня {money(day_live)}"]
        lines += [row(*x) for x in live]
    if paper:
        lines += ["", "🧪 <b>Тесты</b> · без денег"] + [row(*x) for x in paper]
    pb = pairs_block(today)
    if pb:
        lines += ["", pb]
    for u in rewards:
        rl = rewards_digest_line(u)
        if rl:
            lines += ["", rl]
    return "\n".join(lines)


# ---------------------------------------------------------------- commands
def _status_block(s):
    """One bot of /status: name, what it does, state, today, total."""
    unit = s["unit"]
    out = [label(unit)]
    line = f"   {ops.STATE_RU.get(s['state'], esc(s['state']))} {ops.fmt_age(s['since'])}".rstrip()
    out.append(line)
    if s["settles"]:
        out.append(f"   {dot(s['pnl_today'])} сегодня {money(s['pnl_today'], True)} · сделок {len(s['settles'])} "
                   f"(✅{s['wins']} ❌{s['losses']})")
    else:
        out.append(f"   {dot(s['pnl_today'])} сегодня {money(s['pnl_today'], True)} · сделок пока нет")
    extra = []
    if s["pnl_all"] is not None:
        extra.append(f"всего {money(s['pnl_all'])} за {len(s['pnl_by_day'])} дн.")
    if s["open_worst"]:
        extra.append(f"сейчас в сделке {s['open_worst']:.2f}$")
    if extra:
        out.append("   " + " · ".join(extra))
    if s["killed"]:
        out.append(f"   ⛔ остановлен до ручного запуска: {esc(s['kill_reason'])}")
    return out


REWARDS_HOW = """🎁 <b>Как работает бот «Награды» (R)</b>

Polymarket каждый день платит тем, кто держит заявки на покупку и продажу рядом с ценой. На каждый рынок назначена
сумма в день, её делят между всеми, чьи заявки стоят достаточно близко к цене.

1️⃣ Раз в 10 минут бот выбирает до 45 рынков, где его маленькая заявка получит самую большую долю этой суммы.
Рынки, где уже стоит много других, пропускает: там чаще исполняют и меньше платят.
2️⃣ В каждом ставит две заявки по ~20 акций: купить «Да» чуть ниже цены и купить «Нет» чуть выше.
Пока они стоят, капает награда.
3️⃣ Иногда кто-то торгует против нашей заявки — это <b>исполнение</b>. У нас остаётся одна сторона. Бот сразу
докупает вторую: пара «Да» + «Нет» всегда стоит ровно $1, позиция закрыта с потерей в несколько центов на акцию.
4️⃣ Если докупить дорого — бот держит позицию и ставит одну заявку, которая её закроет. Новых заявок в этом рынке
не ставит, пока не закроет.
5️⃣ <b>Заработок = награды − потери на исполнениях.</b>
6️⃣ Стоп: если итог дня (потери плюс надёжная часть наград) хуже −$50, бот выключается до 00:00 UTC и потом
включается сам.

<b>Что значат цифры</b>
💰 <b>награды</b> — расчёт по формуле биржи. Бот бумажный: денег нет, это оценка.
🏝 <b>где мы одни</b> — награды с рынков, где кроме нас никто не стоит. Самая ненадёжная часть: заплатит ли биржа
за неё — проверит только живой тест.
💸 <b>потери</b> — выходы из исполненных заявок и позиции, которые ещё не закрыты (по текущей цене).
🛡 <b>осторожный итог</b> — награды без «где мы одни» минус потери.
✅ <b>честный итог</b> — награды только с тех минут, когда другие мейкеры держали хотя бы половину пула, минус ВСЕ
потери. Живые замеры 14–15 ноября: за пустой и почти пустой пул биржа платит в разы меньше расчёта, и такие заявки
забирают первыми. Только честный итог можно сравнивать с реальными деньгами.

Цифры подробно: /r"""


def _rewards_parts(st):
    """(rewards, alone, losses, total, cautious) of today from an rstatus record; older records lack some keys."""
    rew = st.get("rewards_today") or 0.0
    alone = st.get("alone_today") or 0.0
    loss = st.get("trading_pnl_today") or 0.0
    cautious = st.get("cautious_today")
    if cautious is None:
        low = min(rew, st.get("official_today", rew)) - alone
        cautious = max(low, 0.0) + loss
    return rew, alone, loss, rew + loss, cautious


def _rewards_block(unit):
    """The liquidity-rewards farmer in /status: what it earned today, what it lost, the result. Its income is an
    ESTIMATE of Polymarket's payout, so it is shown apart from the bots' totals."""
    r = ops.rewards_summary(unit)
    if not r:
        return []
    out = [f"🎁 <b>Награды · R</b> · бумага · {ops.STATE_RU.get(r['state'], esc(r['state']))} {ops.fmt_age(r['since'])}"]
    st = r["status"]
    if not st:
        return out + ["   статуса ещё нет"]
    rew, alone, loss, total, cautious = _rewards_parts(st)
    out.append(f"   💰 заработал сегодня (расчёт): {money(rew, True)}  · 🏝 из них где мы одни {money(alone)}")
    out.append(f"   💸 потерял на исполнениях: {money(loss, True)}  · исполнений {st.get('fills_today', 0)}")
    out.append(f"   {dot(total)} итог дня по расчёту: {money(total, True)}  · 🛡 осторожно {money(cautious, True)}")
    if "honest_today" in st:
        out.append(f"   ✅ <b>честный итог дня: {money(st['honest_today'], True)}</b> (награды только там, где другие держат "
                   f"половину пула: {money(st.get('shared_today'))})")
    if st.get("halted"):
        out.append("   ⛔ стоп до 00:00 UTC: итог дня хуже −$50, потом включится сам")
    out.append("   подробно: /r · как работает: /rhow")
    return out


WHY_RU = {"time": "время вышло", "fill": "заявку исполнили", "signal": "остановлен вручную", "kill_file": "STOP",
          "no_market": "не нашлось рынка", "broker_fatal": "биржа отказала в доступе",
          "order_outcome_unknown": "биржа не ответила на заявку", "day_stop": "дневной стоп", "stopped": "остановлен"}


def _usd(x):
    return "нет данных" if x is None else f"{x:.2f}$"


def rewards_live_done(d, who="🧪 <b>Награды · живой тест</b>"):
    """The end of one live rewards test: what the exchange accrued and showed against the paper estimate."""
    pct, top, last, paper = d.get("exch_pct_mean"), d.get("exch_pct_max"), d.get("exch_pct_last"), d.get("paper_share_mean")
    sc, got, est = d.get("scoring_all"), d.get("exch_earned"), d.get("paper_reward")
    sq = d.get("squeezed_after_min")
    lines = [f"{who}: тест закончен ({WHY_RU.get(d.get('why'), esc(d.get('why')))})",
             f"Рынок: <b>{esc(d.get('question'))}</b>", f"Заявки стояли {d.get('quoted_min', 0):.0f} мин · пул {d.get('rate', 0):.0f}$ в день",
             "",
             f"💰 Биржа начислила за тест: <b>{_usd(got)}</b>",
             f"🧮 Бот на бумаге записал бы: {_usd(est)}"
             + (f" (биржа дала {100 * got / est:.0f}% от расчёта)" if got is not None and est else ""),
             "",
             "Наша доля пула по данным биржи: " + ("нет ответа" if pct is None else
                                                   f"лучшая {pct if top is None else top:.0f}%, средняя {pct:.0f}%, "
                                                   f"в конце {pct if last is None else last:.0f}%"),
             f"Доля по расчёту бота: {'—' if paper is None else f'{100 * paper:.0f}%'}",
             ("Другие мейкеры не сжали нашу долю за время теста." if sq is None and pct is not None else
              f"Долю сжали вдвое через {sq:.0f} мин после старта." if sq is not None else "Долю оценить нельзя: биржа не ответила."),
             f"Биржа считала заявки: {'нет ответа' if sc is None else f'{100 * sc:.0f}% замеров'}"]
    if d.get("fills"):
        p = d.get("position") or {}
        lines += ["", f"Исполнений: {d['fills']}. В кошельке: Да {p.get('yes', 0):.0f}, Нет {p.get('no', 0):.0f}, куплено за {p.get('cost', 0):.2f}$"]
    left = d.get("orders_left_open")
    lines += ["", "Заявки сняты, открытых не осталось." if left == 0 else
              "⚠️ Не удалось проверить, что заявок не осталось." if left is None else f"⚠️ Осталось открытых заявок: {left}. Сними: /stop",
              "Подробно: /rlive"]
    return "\n".join(lines)


def format_rewards_live(unit="pmbot-rewards-live"):
    """/rlive: the latest live test of the rewards rule in plain words."""
    r = ops.rewards_live_summary(unit)
    if not r:
        return ("🧪 живой тест «Наград» ещё не запускался.\nЗапуск: /restart pmbot-rewards-live\n"
                "Это РЕАЛЬНЫЕ ДЕНЬГИ: один рынок, две заявки ≈$20, один час. При первом исполнении тест остановится.")
    head = f"🧪 <b>Награды · живой тест</b> 💰 · {ops.STATE_RU.get(r['state'], esc(r['state']))} {ops.fmt_age(r['since'])}"
    if r["refused"]:
        return head + f"\n⛔ запуск отклонён: {esc(r['refused'])}"
    m = r["market"]
    if not m:
        return head + ("\nподходящего рынка не нашлось, заявок не было" if r["no_market"] else "\nвыбирает рынок…")
    out = [head, f"Рынок: <b>{esc(m.get('question'))}</b>",
           f"Пул {m.get('rate', 0):.0f}$ в день · {'в зоне наград мы одни' if m.get('empty') else 'в зоне есть другие мейкеры'}", ""]
    sm = r["samples"]
    if sm and not r["done"]:
        x = sm[-1]
        pct = x.get("exch_pct")
        sc = x.get("scoring")
        out += [f"<b>Сейчас</b> (замеров {len(sm)})",
                f"доля по данным биржи: <b>{'нет ответа' if pct is None else f'{pct:.1f}%'}</b>",
                f"доля по расчёту бота: {100 * x.get('paper_share', 0):.1f}%",
                "биржа считает заявки: " + ("нет ответа" if sc is None else "да" if sc and all(sc.values()) else "не все" if any(sc.values()) else "нет"),
                "заявки: " + (", ".join(f"«{'Да' if k == 'Y' else 'Нет'}» по {v:.2f}" for k, v in sorted((x.get('bids') or {}).items())) or "не стоят"), ""]
    for fl in r["fills"]:
        out.append(f"⚠️ исполнение: «{'Да' if fl.get('side') == 'Y' else 'Нет'}» {fl.get('size', 0):.0f} по {fl.get('price', 0):.2f}")
    if r["done"]:
        out += rewards_live_done(r["done"]).split("\n")[2:-1] + [""]
    if r["earn"]:
        out += ["<b>Счётчик биржи по этому рынку за день</b> (все тесты дня вместе)"] + [f"{d}: <b>{v:.3f}$</b>" for d, v in sorted(r["earn"].items())]
    elif r["earn_days"]:
        out.append("В счётчике биржи за последние дни этого рынка пока нет.")
    else:
        out.append("Начисления биржи ещё не прочитаны.")
    hist = r.get("history") or []
    if len(hist) > 1 or any((h.get("position") or {}).get("cost") for h in hist):
        out += ["", "<b>Все тесты за 8 дней</b>"]
        for h in hist:
            when = datetime.fromtimestamp(h["t"] or 0, timezone.utc).strftime("%d.%m %H:%M")
            if h["refused"]:
                out.append(f"{when} · не запустился: {esc(str(h['refused'])[:80])}")
                continue
            p = h.get("position") or {}
            left = (f" · осталось в кошельке: {'Да' if p.get('yes') else 'Нет'} {p.get('yes') or p.get('no'):.0f} за {p.get('cost', 0):.2f}$"
                    if p.get("cost") else "")
            out.append(f"{when} · {esc((h['question'] or 'рынок не выбран')[:60])} · {WHY_RU.get(h['why'], esc(h['why'] or 'идёт'))}"
                       f" · {h.get('quoted_min') or 0:.0f} мин{left}")
    if r.get("earn_all"):
        out.append("Биржа начислила за наши заявки наград всего по дням: "
                   + ", ".join(f"{d[5:]} {v:.3f}$" for d, v in sorted(r["earn_all"].items()) if v))
    return "\n".join(out)


def format_rewards(unit="pmbot-rewards"):
    """/r: the liquidity-rewards farmer in detail -- today, since the start, by day, what it holds now."""
    r = ops.rewards_summary(unit)
    if not r:
        return "🎁 бот «Награды» (R) не запущен. Запуск: /restart pmbot-rewards\nКак работает: /rhow"
    lines = [f"🎁 <b>Награды · R</b> · бумага (без денег)",
             f"{ops.STATE_RU.get(r['state'], esc(r['state']))} {ops.fmt_age(r['since'])}", ""]
    st = r["status"]
    if not st:
        return "\n".join(lines + ["статуса ещё нет: первые цифры через 5 минут после запуска"])
    rew, alone, loss, total, cautious = _rewards_parts(st)
    real = st.get("realized_today")
    lines += [f"<b>Сегодня</b> (с 00:00 UTC)",
              f"💰 награды (расчёт): {money(rew, True)}",
              f"   🏝 из них где мы одни: {money(alone)}",
              f"💸 потери: {money(loss, True)}"]
    if real is not None:
        lines.append(f"   закрытые выходы: {money(real)} · незакрытые позиции по цене: {money(loss - real)}")
    lines += [f"{dot(total)} итог дня по расчёту: {money(total, True)}",
              f"🛡 осторожный итог: {money(cautious, True)}"]
    if "honest_today" in st:
        lines += [f"✅ <b>честный итог: {money(st['honest_today'], True)}</b>",
                  f"   награды только там, где другие держат половину пула: {money(st.get('shared_today'))}"]
    lines.append("")
    tot_rew = st.get("rewards_total") or 0.0
    tot_trade = st.get("trading_pnl") or 0.0
    lines += [f"<b>С начала</b>",
              f"💰 {money(tot_rew)} (🏝 {money(st.get('alone_total'))}) · 💸 {money(tot_trade)}",
              f"{dot(tot_rew + tot_trade)} итог {money(tot_rew + tot_trade, True)} · 🛡 осторожно "
              f"{money(st.get('cautious_pnl'), True)}"]
    if "honest_pnl" in st:
        lines.append(f"✅ честно: {money(st['honest_pnl'], True)} (награды «другие держат половину» считаются с 15 ноября)")
    lines.append("")
    days = (r.get("days") or [])[-5:]
    if days:
        lines.append("<b>По дням</b> (💰 награды · 🏝 одни · 💸 потери → 🛡 осторожно)")
        for d in days:
            dr, da, dt = d.get("rewards") or 0.0, d.get("alone") or 0.0, d.get("trading_pnl_day") or 0.0
            dc = max(min(dr, d.get("official", dr)) - da, 0.0) + dt
            lines.append(f"{esc(str(d['day'])[5:])}: 💰 {money(dr)} · 🏝 {money(da)} · 💸 {money(dt)} → 🛡 {money(dc, True)}")
        lines.append("")
    lines += ["<b>Сейчас</b>",
              f"рынков {st.get('markets', 0)}, заявки стоят в {st.get('quoting', 0)} (одни в {st.get('alone_now', 0)}) "
              f"· на ${st.get('bids_usd', 0):.0f}",
              f"📦 незакрытые позиции: рынков {st.get('open_positions', '?')}, куплены за ${st.get('unhedged_usd', 0):.0f}, "
              f"сейчас стоят ${st.get('inv_value', 0):.0f}",
              f"исполнений сегодня {st.get('fills_today', 0)} · закрыто докупкой {st.get('hedges_today', 0)} "
              f"(потеряно {money(-(st.get('hedge_loss_today') or 0))})"]
    lines.append("⛔ стоп до 00:00 UTC: итог дня хуже −$50" if st.get("halted")
                 else f"стоп: если осторожный итог дня станет хуже −$50 (сейчас {money(cautious)})")
    if st.get("feed") is False:
        lines.append("⚠️ поток цен молчит: заявки сняты, пока он не вернётся")
    lines += ["", "Живые замеры 14–15 ноября: за пустой пул биржа начислила в ~5 раз меньше расчёта, чужие мейкеры пришли "
                  "за минуты, одинокие заявки забирали за секунды. Поэтому верный итог — ✅ честный. Как работает: /rhow"]
    return "\n".join(lines)


def rewards_digest_line(unit="pmbot-rewards"):
    """One line for the digest, or None when the farmer has no status."""
    r = ops.rewards_summary(unit)
    if not r or not r["status"]:
        return None
    rew, alone, loss, total, cautious = _rewards_parts(r["status"])
    halted = " · ⛔ стоп до 00:00" if r["status"].get("halted") else ""
    st = r["status"]
    honest = f" · ✅ честно {money(st['honest_today'], True)}" if "honest_today" in st else ""
    return (f"🎁 <b>Награды · R</b> (бумага), сегодня: 💰 заработал {money(rew)} (🏝 где одни {money(alone)}) · "
            f"💸 потерял {money(loss)} · итог {money(total, True)} · 🛡 осторожно {money(cautious)}{honest}{halted} · /r")


@ops.unit_snapshot()
def format_status():
    """/status (reports/88): real money first, then the tests, the data recorders and what is shelved or being built. Only running
    units are listed: a strategy that was dropped or a test that was switched off is not shown. Real money and paper are never
    added together (the owner read a paper +$20 as his own on 10 Nov); the day's real-money total includes a live unit stopped
    during the day."""
    live, paper, day_stopped, stopped_live, live_today = [], [], [], 0.0, 0.0
    settled_live = []
    for unit in ops.BOT_UNITS:
        s = ops.bot_summary(unit)
        is_live = s["mode"] == "live"
        if is_live:
            settled_live.extend(s["settles"])
            live_today += s["pnl_today"] or 0.0
        if s["state"] not in RUNNING:
            if is_live and (s["killed"] or s.get("manual_hold")):
                day_stopped.append(s)              # its own day stop: the owner must know, and restart it by hand
            elif is_live and s["pnl_today"]:
                stopped_live += s["pnl_today"]
            continue
        (live if is_live else paper).append(s)
    lines = [f"📊 <b>Боты</b> · {hhmm(time.time())} UTC"]
    w = ops.wallet_line()
    if w:
        lines.append(f"💼 {esc(w)}")
    lines += [f"💰 сегодня на реальных деньгах: {money(live_today, True)}"]
    estimates = [e["market_pnl"] for e in settled_live if e.get("market_pnl") is not None]
    if estimates:
        lines.append(f"   По ставкам рынков ≈ {money(sum(estimates), True)} за {len(estimates)} из {len(settled_live)} "
                     "расчётов сегодня. Выше — учёт для стопов.")
    budget = ops.shared_budget_line(live + day_stopped)
    if budget:
        lines.append(f"🛡 {esc(budget)}")
    lines += ["", "💰 <b>НА РЕАЛЬНЫХ ДЕНЬГАХ</b>"]
    for s in live:
        lines += _card(s, True)
    for s in day_stopped:
        icon, name, _ = BOTS.get(s["unit"], ("•", s["unit"], ""))
        if s.get("manual_hold") and not s["killed"]:
            lines += [f"{icon} <b>{esc(name)}</b>",
                      f"   ⛔ Два стоп-дня подряд. Для запуска нужен <code>/restart {esc(s['unit'])}</code>"]
            continue
        lines += [f"{icon} <b>{esc(name)}</b>",
                  f"   ⛔ дневной стоп: сегодня {money(s['pnl_today'], True)} · сам не включится, завтра: "
                  f"<code>/restart {esc(s['unit'])}</code>"]
    if not live and not day_stopped:
        lines.append("   сейчас ни один бот на деньгах не запущен")
    if abs(stopped_live) >= 0.005:
        lines.append(f"   ⏹ остановленные сегодня: {money(stopped_live)}")
    tests = list(paper)
    for unit in ops.REWARD_LIVE_UNITS:          # the rewards live test is real money too
        if ops.unit_state(unit)[0] in RUNNING and ops.rewards_live_summary(unit):
            lines += format_rewards_live(unit).split("\n")[:3] + ["   подробно: /rlive"]
    rewards = [u for u in ops.REWARD_UNITS if ops.unit_state(u)[0] in RUNNING]
    if tests or rewards:
        lines += ["", "🧪 <b>ТЕСТЫ</b> · без денег"]
        for s in tests:
            lines += _card(s, False)
        for unit in rewards:
            block = _rewards_block(unit)
            if block:
                lines += block
    recs = []
    for unit in ["pmbot-recorder"] + ops.WEATHER_UNITS + ops.RESEARCH_UNITS:
        st, since = ops.unit_state(unit)
        if st in RUNNING:
            icon, name, _ = BOTS.get(unit, ("•", unit, ""))
            note = ops.rec_note(unit)
            mark = "🟢" if st == "active" else ops.STATE_RU.get(st, esc(st))
            recs.append(f"{icon} <b>{esc(name)}</b> {mark} {ops.fmt_age(since)}" + (f" · {esc(note)}" if note else ""))
    if recs:
        lines += ["", "📡 <b>СБОР ДАННЫХ</b>"] + recs
    if SHELF:
        lines += ["", "🗂 <b>ОТЛОЖЕНО И В РАБОТЕ</b>"] + [f"{i} <b>{esc(n)}</b> — {esc(t)}" for i, n, t in SHELF]
    if os.path.exists(ops.KILL_FILE):
        lines += ["", "⛔ <b>файл STOP есть</b>: торговля остановлена (/resume — снять)"]
    g = ops.git_info()
    lines += [LINE, f"<code>{esc(g['branch'])} {esc(g['commit'])}</code>"]
    return "\n".join(lines)


def _live_coverage(closed):
    """Group confirmed live settlements by underlying market, keeping one fee basis for the period."""
    def valid(value):
        return type(value) in (int, float) and math.isfinite(value)

    if not closed:
        return None
    market = all(valid(e.get("market_pnl")) for _, e in closed)
    field = "market_pnl" if market else "pnl"
    grouped = {}
    for i, (unit, event) in enumerate(closed):
        value = event.get(field)
        if not valid(value):
            return None  # Never silently remove an unknown amount from the denominator.
        key = event.get("key")
        # A 15-minute and an hourly contract can start together. Multiple
        # strategies trading the very same contract share its economic outcome.
        group = (key, _window_length(unit, event)) if isinstance(key, str) and key else (None, i)
        grouped.setdefault(group, []).append(value)
    totals = [round(math.fsum(values), 6) for values in grouped.values()]
    wins = [v for v in totals if v > 0]
    losses = [-v for v in totals if v < 0]
    plus, minus = math.fsum(wins), math.fsum(losses)
    return dict(wins=len(wins), losses=len(losses), flat=totals.count(0), plus=plus, minus=minus,
                net=round(plus - minus, 6), ratio=plus / minus if minus else None, market=market)


def _coverage_text(s, period):
    def amount(value):
        if 0 < abs(value) < .005:
            return f"{value:+.6f}".rstrip("0").replace("-", "−") + "$"
        return money(value)

    basis = "по ставкам рынков" if s["market"] else "по учёту для стопов"
    flat = f" · в ноль {s['flat']}" if s["flat"] else ""
    ratio = f"{s['ratio']:.2f}$ на 1$ потерь" if s["ratio"] is not None else "убытков пока нет"
    return (f"<b>{period}</b> · {basis} ≈ <b>{amount(s['net'])}</b>\n"
            f"В плюс {s['wins']} ({amount(s['plus'])}) · в минус {s['losses']} ({amount(-s['minus']) if s['minus'] else '0$'})"
            f"{flat} · {ratio}")


def format_trades(n=10):
    rows = []
    now = time.time()
    for unit in ops.BOT_UNITS:
        journal, _, mode = ops.bot_paths(unit)
        if not journal:
            continue
        for e in ops.events_since(journal, now - 3 * 86400, "settle"):
            if e["type"] == "settle":
                rows.append((e["t"], unit, mode, e))
    rows.sort(key=lambda r: r[0])
    if not rows:
        return "сделок пока нет"
    out = []
    real = [(t, unit, e) for t, unit, mode, e in rows if mode == "live" and t <= now]
    if real:
        out.append("💰 <b>Реальные рынки</b> · по времени подтверждения, UTC")
        for period, since in (("Сегодня", now - now % 86400), ("За 72 ч", now - 3 * 86400)):
            batch = [(unit, e) for t, unit, e in real if t >= since]
            if batch:
                s = _live_coverage(batch)
                out.append(_coverage_text(s, period) if s else f"{period} · не все суммы известны")
        out.append("")
    out += [f"🧾 <b>Последние {min(n, len(rows))} окон</b> · UTC",
            "💰 реальные деньги по учёту для стопов · 🧪 тесты", ""]
    for _, unit, mode, e in rows[-n:]:
        pnl = e.get("pnl", 0) or 0
        win = side_name(e.get("key"), e.get("winner"))
        if is_yes_no(e.get("key")) and "up" in e:
            pos = " ".join(f"{n} {_quantity(e.get(k, 0))}" for n, k in (("Да", "up"), ("Нет", "down")) if e.get(k))
        else:
            pos = f"U{_quantity(e.get('up', 0))}/D{_quantity(e.get('down', 0))}" if "up" in e else esc(e.get("side", ""))
        length = _window_length(unit, e)
        badge = "💰" if mode == "live" else "🧪"
        out.append(f"{badge} {dot(pnl)} {label(unit, False)} {window_name(e.get('key'), length)} → {esc(win)} "
                   f"{pos} {money(pnl, True)}")
    return "\n".join(out)


def format_server():
    return "🖥 <b>Сервер</b>\n" + esc(ops.format_server())
