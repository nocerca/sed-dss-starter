# Проверки и материалы

Все средства тестирования находятся здесь. Unit/REST-тесты используют временную SQLite и синтетические тексты; browser/ — отдельный тестовый сервер; gateway/ и compose.gateway.yaml — настоящий OpenClaw с тестовой моделью и PostgreSQL во внутренней сети.

- tools/ — генераторы DOCX, smoke, проверка наборов, экспорт Postman и gateway harness.
- postman/ — импортируемые коллекция и пустое окружение.
- materials/synthetic/ — разрешённая публичная синтетика.
- materials/private/ — игнорируемые оригиналы, инструкция, локальные результаты и производные; никакого внешнего вызова.

```powershell
python -m pytest -q
python tests/tools/create_letter_demos.py
python tests/tools/check_letter_demos.py
python tests/tools/create_regression_letters.py
python tests/tools/check_letter_demos.py --directory tests/materials/private/regression_letters
python tests/tools/smoke_test.py --language
python tests/tools/smoke_test.py --llm --language
python tests/browser/check_frontend.py
python tests/tools/check_gateway.py
python tests/tools/create_policy_suite.py
python tests/tools/check_policy_suite.py
python tests/tools/check_renderer_stability.py --attempts 30 --check-processes
```

Исходный набор: десять контролируемых дефектов и два допустимых контроля. Дополнительный: шесть дефектов и два контроля интервалов/controls/таблиц. Checker отвергает частный или выходящий за каталог manifest до сетевого вызова. Эти прогоны проверяют поведение программы, не экспертную точность. Контроль двойного интервала не должен становиться отрицательным примером.

Для независимых временных измерений нужны use_cache=false и свежий Idempotency-Key. Повторный hit не является новым измерением. Приватная сверка тестового письма и отчёт находятся в materials/private/live_demo/; их нельзя переносить в публичные тесты.

Расширенный набор содержит 87 искусственных DOCX. В нём проверяются даты, шрифты, интервалы, расстояния перед подписью, адресаты, контакты, приложения, нумерация, этикет, ссылки и языковые шаблоны. Случаи с «в электронном виде» и электрическим оборудованием служат контролями для смысловой проверки формы передачи приложения. Созданные DOCX и результаты сохраняются в `materials/private/policy_suite/`. Запускайте прогоны последовательно, поскольку renderer выполняет одну конвертацию одновременно.

Команда `python tests/tools/check_report_expectations.py --expectations <JSON-ожиданий> --report <отчёт>` сравнивает сохранённый отчёт со списком ожидаемых находок и запрещённых ложных срабатываний. Для нового локального прогона используйте `--letter <DOCX> --llm` вместо `--report`. Рабочие файлы сверки хранятся в `materials/private/live_demo/`. Сравнение отмечает дополнительные содержательные замечания для ручной оценки.

Повтор локальной частной сверки: `python tests/tools/check_private_letter.py <путь-к-DOCX-в-private> --expectations <частный-JSON-ожиданий>`. Команда обращается только к localhost, явно выключает модель и кэш, проверяет неизменность оригинала и сохраняет отчёт/матрицу рядом с письмом. Ожидания и результаты остаются игнорируемыми. Правила и язык проверяются независимо от модели.
