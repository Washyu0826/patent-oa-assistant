# 假日表的來源與授權

每個檔案的 `source` 和 `metadata.sources` 寫著它抄自哪裡。同一年有兩個版本時，用號碼大的那個（`TW_2027.2` 取代 `TW_2027.1`，日期相同，後者逐日對過官方檔案）。

**臺灣**
行政院人事行政總處　2026　中華民國政府行政機關辦公日曆表（115 年、116 年）
此開放資料依政府資料開放授權條款（Open Government Data License）進行公眾釋出，使用者於遵守本條款各項規定之前提下，得利用之。
政府資料開放授權條款：https://data.gov.tw/license

**日本**
出典：「国民の祝日」について（内閣府）（https://www8.cao.go.jp/chosei/shukujitsu/gaiyou.html）、PDL1.0（https://www.digital.go.jp/resources/open_data/public_data_license_v1.0）を加工して作成

**其他**
- 韓國：우주항공청 월력요항（官方公布的年曆），一開始取自 Nager.Date，之後逐日對過官方公告
- 中國大陸：國務院辦公廳關於部分節假日安排的通知
- 歐洲專利局：Official Journal of the EPO（受理處休館日公告）
- 美國：依 5 U.S.C. 6103 推算

`tests/unit/test_fetch_holidays.py` 檢查格式；更新用 `scripts/fetch_holidays.py`。
