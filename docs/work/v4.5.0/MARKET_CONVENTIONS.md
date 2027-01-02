# Market conventions, each from its publisher

Rendered by `docs/audit/scripts/programme_v45.py` from `conventions.json` beside it; never
edited by hand.

What the archaeology and the experiments rest on when they say what a market does. Each line
is a fact read from the source it names on the day it states; nothing here is a default of the
engine, which ships no market data (BDY-013). Where a source is secondary, it says so.

## Mainland China

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M01 | Bought securities may not be sold before settlement, except where turn-around trading is implemented (3.1.4); 3.1.5 lists what may be turned around the same day: bond, money-market, gold, commodity and cross-border ETFs, and warrants | Shanghai Stock Exchange, Trading Rules (2026 Revision), courtesy translation: <https://english.sse.com.cn/start/sserules/stocks/trading/c/10825757/files/d263e3a87f37436ca2f8e5bcfc4ff001.pdf> | 2026-04-24 | 2026-12-30 | A share bought on one trading day may be sold from the next | V45-F05 |
| M02 | Buys in multiples of 100 (3.3.8); a remainder under 100 is sold in a single order; at most 1,000,000 an order (3.3.9) | Shanghai Stock Exchange, Trading Rules (2026 Revision): <https://english.sse.com.cn/start/sserules/stocks/trading/c/10825757/files/d263e3a87f37436ca2f8e5bcfc4ff001.pdf> | 2026-04-24 | 2026-12-30 | none | V45-F04 |
| M03 | Limit = previous close x (1 +/- 10%), to the nearest tick, and at least a tick away (3.3.13, 3.3.17); none for the first five days after listing; STAR 20% (6.6) | Shanghai Stock Exchange, Trading Rules (2026 Revision): <https://english.sse.com.cn/start/sserules/stocks/trading/c/10825757/files/d263e3a87f37436ca2f8e5bcfc4ff001.pdf> | 2026-04-24 | 2026-12-30 | none | V45-F11 |
| M04 | STAR limit orders of 200 to 100,000 shares, market orders of 200 to 50,000; an odd lot under 200 sold in one order (6.7) | Shanghai Stock Exchange, Trading Rules (2026 Revision): <https://english.sse.com.cn/start/sserules/stocks/trading/c/10825757/files/d263e3a87f37436ca2f8e5bcfc4ff001.pdf> | 2026-04-24 | 2026-12-30 | none | V45-F04 |
| M05 | Opening call 9:15 to 9:25, continuous 9:30 to 11:30 and 13:00 to 14:57, closing call 14:57 to 15:00 (2.4.2); orders are for the day (3.3.18); A-share tick 0.01 (3.3.11) | Shanghai Stock Exchange, Trading Rules (2026 Revision): <https://english.sse.com.cn/start/sserules/stocks/trading/c/10825757/files/d263e3a87f37436ca2f8e5bcfc4ff001.pdf> | 2026-04-24 | 2026-12-30 | none | experiments on A-shares |
| M37 | Stamp duty on a sale of shares is 0.05%, halved from 0.1% on 28 August 2023, and a purchase pays none | State Council of the People's Republic of China, policy watch: <https://english.www.gov.cn/policies/policywatch/202308/28/content_WS64ec5513c6d0868f4e8dee23.html> | 2023-08-28 | 2027-01-02 | none | S45-02, S45-03 |

## Hong Kong

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M06 | Stamp duty 0.1% on each side, rounded up to the next dollar; trading fee 0.00565% on each side, to the cent | HKEX, fees for securities (Hong Kong): <https://www.hkex.com.hk/Services/Rules-and-Forms-and-Fees/Fees/Securities-(Hong-Kong)/Trading/Transaction?sc_lang=en> | undated page | 2026-12-30 | The rates as shown on the day read; earlier rates are not assumed | V45-F07 |
| M07 | SFC transaction levy 0.0027% and AFRC levy 0.00015% on each side, to the cent | HKEX, fees for securities (Hong Kong): <https://www.hkex.com.hk/Services/Rules-and-Forms-and-Fees/Fees/Securities-(Hong-Kong)/Trading/Transaction?sc_lang=en> | undated page | 2026-12-30 | as above | V45-F07 |
| M33 | A short sale of a designated security is not made below the best current ask in the continuous session, nor below the session's reference price in the opening and closing auctions; market makers' and named hedging sales are excepted | HKEX, Regulated Short Selling: <https://www.hkex.com.hk/Services/Trading/Securities/Overview/Regulated-Short-Selling?sc_lang=en> | 2017-07-21 | 2026-12-30 | The exceptions are not modelled | V45-F26 |

## Japan

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M08 | Daily limits are yen amounts set by the base price: 30 under 100 yen, 400 from 1,500 to under 2,000 | Japan Exchange Group, daily price limits: <https://www.jpx.co.jp/english/equities/trading/domestic/06.html> | undated page | 2026-12-30 | Only the rows quoted here are used | V45-F11 |
| M09 | A year-end dividend is recorded on 31 March and paid in late June: Nintendo recorded 31 March 2024 and paid 28 June 2024 | Nintendo, investor relations: <https://nintendo.co.jp/ir/en/stock/dividend/index.html> | fiscal 2024 | 2026-12-30 | One issuer's dates stand for the pattern, not for every issuer | V45-F09 |
| M35 | The Tokyo Stock Exchange's afternoon session closes at 15:30, and not at 15:00, from 5 November 2024 | Japan Exchange Group, news release: <https://www.jpx.co.jp/english/corporate/news/news-releases/1030/20241105-01.html> | 2024-11-05 | 2026-12-31 | none | S45-01, S45-10 |
| M36 | 15.315% is withheld from a listed share's dividend paid to a holder abroad, 15% with the reconstruction surtax of 2.1% on it, before any treaty | National Tax Agency, income tax guide; PwC Worldwide Tax Summaries: <https://taxsummaries.pwc.com/Japan/Corporate/Withholding-taxes> | 2024 | 2026-12-31 | No treaty is applied | S45-01 |

## Taiwan

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M10 | Limit 10% either side of the opening reference price; 0.3% transaction tax on the seller of shares and 0.1% of ETFs; a trading unit of 1,000 shares, less in the odd-lot session | Taiwan Stock Exchange, trading mechanism: <https://www.twse.com.tw/en/products/system/trading.html> | undated page | 2026-12-30 | none | V45-F07, V45-F11 |

## Korea

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M11 | Securities transaction tax from 1 January 2026: KOSPI 0.20% with the rural surtax, KOSDAQ 0.20%; KOSDAQ was 0.15% | EY Global Tax News 2026-0126: <https://globaltaxnews.ey.com/news/2026-0126-korea-enacts-2026-tax-reform-bill> | 2026-01-06 | 2026-12-30 | A secondary source; the exchange's own page was not found | V45-F07 |

## India

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M12 | Tax on a futures sale 0.0125% to 30 September 2024, 0.02% from 1 October 2024 and 0.05% from 1 April 2026; on an option sale 0.0625%, 0.1% and 0.15% of premium; delivery 0.1% on both sides; to the nearest rupee, 50 paise up | Zerodha support, from the exchanges' circulars: <https://support.zerodha.com/category/trading-and-markets/trading-faqs/articles/how-is-the-securities-transaction-tax-stt-calculated> | 2026 | 2026-12-30 | A broker's statement of the statutory rates | V45-F07, V45-F08 |

## United States

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M13 | The standard cycle moved from two business days to one for trades from 28 May 2024 (rule 15c6-1) | Securities and Exchange Commission, T+1 FAQ: <https://www.sec.gov/exams/educationhelpguidesfaqs/t1-faq> | 2024 | 2026-12-30 | none | V45-F08 |
| M14 | After a fall of 10% from the prior close, short sales only above the national best bid for the rest of that day and the next (Regulation SHO, rule 201) | Securities and Exchange Commission, release 34-61595: <https://www.sec.gov/files/rules/final/2010/34-61595.pdf> | 2010-02-26 | 2026-12-30 | The rule as adopted; no later amendment was searched for | V45-F26 |
| M15 | Micro bitcoin future: a tenth of a bitcoin, 5.00 a bitcoin tick | CME Group, contract specifications: <https://www.cmegroup.com/markets/cryptocurrencies/bitcoin/micro-bitcoin/specs> | 2026-12 | 2026-12-30 | none | V45-F31 |
| M16 | Crude oil options valued by Bachelier's model from the margin cycle of 22 April 2020, to allow negative prices and strikes | CME Clearing, advisory 20-171: <https://www.cmegroup.com/notices/clearing/2020/04/Chadv20-171.html> | 2020-04-21 | 2026-12-30 | none | V45-F21 |
| M29 | A short first interest payment on a Treasury security is the daily amount of its half-year times the days from issue: 41.42 on 1,000 of 8 3/8% issued 2 July 1990 and paid 31 December. A long one adds a whole half-year: 55.21 on 1,000 of 7 7/8% issued 3 December 1990 and first paid 15 August 1991. Prices at issue of a regular, a short and a long first period: 99.057893, 99.838183 and 99.805118. A note maturing on 30 June pays on 31 December | Department of the Treasury, 31 CFR Part 356, Appendix B, sections I.A and II: <https://www.law.cornell.edu/cfr/text/31/appendix-B_to_part_356> | 1990 examples, in force | 2026-12-30 | The Treasury discounts the first fraction of a period by simple interest; the engine compounds it, and is compared by that ratio | V45-F17, V45-F38 |
| M30 | The nearest crude oil future settled at 18.27 on 17 April 2020 and at -37.63 on the 20th, and the next one at 20.43 | Energy Information Administration, Cushing, OK Crude Oil Future Contracts 1 and 2: <https://www.eia.gov/dnav/pet/hist/RCLC1D.htm> | 2024 | 2026-12-30 | That EIA's daily value is the settlement: the page does not say | V45-F02, V45-F18 |
| M31 | The Dow Jones Industrial Average closed at 260.64 on 28 October 1929, down 38.33, at 230.07 on the 29th, down 30.57, and at 258.47 on the 30th | Wikipedia, Wall Street crash of 1929; Federal Reserve History for the two falls: <https://en.wikipedia.org/wiki/Wall_Street_crash_of_1929> | read 30 December 2026 | 2026-12-30 | An encyclopedia's figures, which agree with the Federal Reserve's percentages | V45-F24 |
| M32 | A short sale is not executed or displayed at or below the national best bid while the rule is in force; one displayed above the bid when it was first displayed may be executed later (rule 201(b)(1)) | 17 CFR 242.201, Cornell Legal Information Institute: <https://www.law.cornell.edu/cfr/text/17/242.201> | last amendment cited 2024-04-15 | 2026-12-30 | none | V45-F26 |
| M34 | The May 2020 crude oil contract fell from 17.73 to settle at -37.63 dollars a barrel on 20 April 2020, the day before it expired: the first price below zero in the 37 years it had been listed | Commodity Futures Trading Commission, release 8315-20, on its staff's interim report: <https://www.cftc.gov/PressRoom/PressReleases/8315-20> | 2020-11-23 | 2026-12-30 | none | V45-F21, V45-F46 |
| M39 | The reference index for a day of a Treasury inflation-indexed security is read between the consumer price indexes of the third and the second month before, by the day of the month; it and the index ratio are cut to six decimals and rounded to five | Department of the Treasury, 31 CFR Part 356, Appendix B, section I.B: <https://www.law.cornell.edu/cfr/text/31/appendix-B_to_part_356> | in force | 2027-01-02 | The sentence on precision was read in a copy of the regulation | S45-14, V45-F60 |
| M40 | No consumer price index was published for October 2025. The Treasury uses 325.604 for it, worked out from September's by its own rule | Department of the Treasury, press release sb0324: <https://home.treasury.gov/news/press-releases/sb0324> | 2025 | 2027-01-02 | none | S45-14 |

## United Kingdom

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M17 | Stamp duty reserve tax 0.5% of consideration on a purchase, to the nearest penny, a half up: 13.4547 is 13.45 and 13.4550 is 13.46 | HM Revenue and Customs, STSM031070 and STSM014030: <https://www.gov.uk/hmrc-internal-manuals/stamp-taxes-shares-manual/stsm014030> | undated page | 2026-12-30 | none | V45-F01, V45-F07 |
| M18 | Shares in London, Johannesburg and Tel Aviv are quoted in pence, cents and agorot: hundredths of the currency | Refinitiv developer community: <https://community.developers.refinitiv.com/discussion/25823/how-to-tell-that-a-quote-is-in-pennies> | undated page | 2026-12-30 | A vendor's statement, not the exchanges' | V45-F01 |
| M42 | The closing spot rate most funds are measured by is fixed at 4 p.m. in London: the median of what is seen in the five minutes around it, from two and a half before to two and a half after | FTSE Russell, WMR FX Benchmarks methodology, version 32, section 4.4: <https://www.lseg.com/content/dam/ftse-russell/en_us/documents/ground-rules/wmr-fx-methodology.pdf> | 2026-11 | 2027-01-02 | The experiment samples every 30 seconds and not each second | S45-20 |

## European Union

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M19 | The tick is set by the price range and by a liquidity band recalculated each year (RTS 11) | European Securities and Markets Authority: <https://www.esma.europa.eu/sites/default/files/library/2015/11/2015-1468_trading_venue_briefing.pdf> | 2015 | 2026-12-30 | That a share's tick table can change yearly; the table's figures are not used | V45-F08 |
| M41 | A currency-hedged share class of a UCITS is not hedged beyond 105% of its net asset value, nor short of 95% of the part of it that is to be hedged, and neither is carried from month to month | European Securities and Markets Authority, Opinion on UCITS share classes, ESMA34-43-296, paragraph 26: <https://www.esma.europa.eu/sites/default/files/library/opinion_on_ucits_share_classes.pdf> | 2017-01-30 | 2027-01-02 | none | S45-20, V45-F63 |

## Israel

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M20 | The trading week moved from Sunday-Thursday to Monday-Friday on 5 January 2026; Fridays 10:00 to 14:00 | Globes: <https://en.globes.co.il/en/article-1001531000> | 2026-01-05 | 2026-12-30 | A newspaper's report of the exchange's change | V45-F08 |

## Saudi Arabia

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M21 | Sunday to Thursday; T+2; 10% either side of the previous close, 30% for the first three days of a listing | Saudi Exchange, capital market overview; Sahm Capital: <https://www.saudiexchange.sa/wps/portal/saudiexchange/rules-guidance/capital-market-overview> | undated page | 2026-12-30 | none | V45-F11, experiments |

## Australia

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M22 | Rate futures are quoted as 100 less a yield. A bond contract is worth 1000 x (c(1 - v^n)/i + 100 v^n), v, v^n and the annuity term rounded to 8 places and the value to the cent: 95.505 is 104,180.10 for three years and 95.500 is 111,972.78 for ten | ASX, Interest Rate Derivatives Price and Valuation Guide: <https://www.asx.com.au/content/dam/asx/participants/derivatives-market/ird/ird-pricing-guide.pdf> | 2025 | 2026-12-30 | none | V45-F12 |
| M23 | A 90-day bill contract is worth 1,000,000 x 365 / (365 + yield x 90 / 100): 987,821.38 at 95.00 | ASX, Interest Rate Derivatives Price and Valuation Guide: <https://www.asx.com.au/content/dam/asx/participants/derivatives-market/ird/ird-pricing-guide.pdf> | 2025 | 2026-12-30 | none | V45-F12 |

## New Zealand

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M24 | The 90-day bill contract by the same formula: 991,443.71 at 96.50 | ASX, Interest Rate Derivatives Price and Valuation Guide: <https://www.asx.com.au/content/dam/asx/participants/derivatives-market/ird/ird-pricing-guide.pdf> | 2025 | 2026-12-30 | none | V45-F12 |

## South Africa

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M25 | Securities transfer tax 0.25% on a purchase; T+3 | South African Revenue Service; JSE; Clearstream: <https://www.sars.gov.za/types-of-tax/securities-transfer-tax/> | undated page | 2026-12-30 | none | V45-F07, experiments |

## Nigeria

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M26 | T+3 to T+2 for trades from 28 November 2025 and T+1 from 1 June 2026 | Securities and Exchange Commission, Nigeria: <https://www.sec.gov.ng/for-investors/keep-track-of-circulars/transition-to-t1-settlement-cycle-in-the-nigerian-capital-market/> | 2026 | 2026-12-30 | none | V45-F08 |

## Brazil

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M27 | The one-day interbank future is quoted as a yearly rate compounded over 252 business days, and is worth 100,000 points at expiry | B3, One-day Interbank Deposit Futures: <https://www.b3.com.br/en_us/products-and-services/trading/interest-rates/one-day-interbank-deposit-futures.htm> | undated page | 2026-12-30 | none | V45-F27, a limitation |

## Crypto venues

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M28 | A coin-margined contract is a fixed sum of dollars settled in the coin: a long gains quantity x (1/entry - 1/exit); BitMEX's is 1 dollar, Deribit's 10, Binance's bitcoin contract 100 | Bybit help centre; BitMEX and Deribit contract pages: <https://www.bybit.com/en/help-center/article/Profit-Loss-calculations-Inverse-Contracts> | undated page | 2026-12-30 | none | V45-F12 |

## France

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M38 | A tax of 0.4% is paid on a purchase of shares of a French company worth more than a billion euros on 1 December of the year before, 0.3% until 31 March 2025 | Clearstream, tax announcement C25007: <https://www.clearstream.com/clearstream-en/res-library/tax-announcements/c25007-4309120> | 2025 | 2027-01-02 | Each purchase is taxed; the tax is on a day's net purchases | S45-09, V45-F56 |

## Several

|  | Convention | Publisher and source | Dated | Read | Assumed | Used for |
| --- | --- | --- | --- | --- | --- | --- |
| M43 | The days New York, the euro's payment system and Tokyo do not settle money | Federal Reserve, K.8; European Central Bank; Cabinet Office of Japan: <https://www.federalreserve.gov/aboutthefed/k8.htm> | 2026-12-31 | 2027-01-02 | The pages give 2026 and later. The days of 2023 to 2025 are worked out from the same holidays, and Tokyo's banks are taken to close from 31 December to 3 January | S45-12, S45-19 |
