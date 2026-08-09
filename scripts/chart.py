#!/usr/bin/env python3
"""离线四柱基础排盘。

This module deliberately exposes its calendar policies in the JSON output.  The
solar-term solver is a low-precision apparent-sun model suitable for selecting
the month away from a boundary; callers must flag dates close to a term for
independent verification.
"""
from __future__ import annotations

import argparse
import calendar
import json
import math
from datetime import datetime, timedelta, timezone

GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
JIAZI = [GAN[i % 10] + ZHI[i % 12] for i in range(60)]
JIE = {"立春": (2, 4, "寅"), "惊蛰": (3, 6, "卯"), "清明": (4, 5, "辰"),
       "立夏": (5, 6, "巳"), "芒种": (6, 6, "午"), "小暑": (7, 7, "未"),
       "立秋": (8, 7, "申"), "白露": (9, 8, "酉"), "寒露": (10, 8, "戌"),
       "立冬": (11, 7, "亥"), "大雪": (12, 7, "子"), "小寒": (1, 5, "丑")}
TERM_DEG = {"立春": 315, "惊蛰": 345, "清明": 15, "立夏": 45,
            "芒种": 75, "小暑": 105, "立秋": 135, "白露": 165,
            "寒露": 195, "立冬": 225, "大雪": 255, "小寒": 285}
MONTH_BRANCHES = "寅卯辰巳午未申酉戌亥子丑"
ELEMENTS = "木火土金水"
HIDDEN_STEMS = {
    "子": "癸", "丑": "己癸辛", "寅": "甲丙戊", "卯": "乙",
    "辰": "戊乙癸", "巳": "丙戊庚", "午": "丁己", "未": "己丁乙",
    "申": "庚壬戊", "酉": "辛", "戌": "戊辛丁", "亥": "壬甲",
}
NAYIN = (
    "海中金", "炉中火", "大林木", "路旁土", "剑锋金", "山头火",
    "涧下水", "城头土", "白蜡金", "杨柳木", "泉中水", "屋上土",
    "霹雳火", "松柏木", "长流水", "沙中金", "山下火", "平地木",
    "壁上土", "金箔金", "覆灯火", "天河水", "大驿土", "钗钏金",
    "桑柘木", "大溪水", "沙中土", "天上火", "石榴木", "大海水",
)
XUNKONG = ("戌亥", "申酉", "午未", "辰巳", "寅卯", "子丑")


def solar_longitude(dt: datetime) -> float:
    """Low-precision apparent solar longitude in degrees."""
    utc = dt.astimezone(timezone.utc)
    jd = utc.timestamp() / 86400 + 2440587.5
    t = (jd - 2451545.0) / 36525
    mean = (280.46646 + 36000.76983 * t + 0.0003032 * t * t) % 360
    anomaly = math.radians((357.52911 + 35999.05029 * t - 0.0001537 * t * t) % 360)
    center = ((1.914602 - 0.004817 * t - 0.000014 * t * t) * math.sin(anomaly)
              + (0.019993 - 0.000101 * t) * math.sin(2 * anomaly)
              + 0.000289 * math.sin(3 * anomaly))
    omega = math.radians(125.04 - 1934.136 * t)
    return (mean + center - 0.00569 - 0.00478 * math.sin(omega)) % 360


def term_time(year: int, name: str, offset: int = 8) -> datetime:
    month, day, _ = JIE[name]
    tz = timezone(timedelta(hours=offset))
    center = datetime(year, month, day, 12, tzinfo=tz)
    lo, hi = center - timedelta(days=4), center + timedelta(days=4)
    target = TERM_DEG[name]
    def delta(x: float) -> float:
        return (x - target + 180) % 360 - 180
    for _ in range(48):
        mid = lo + (hi - lo) / 2
        if delta(solar_longitude(mid)) < 0:
            lo = mid
        else:
            hi = mid
    return hi.replace(tzinfo=None)


def equation_of_time_minutes(dt: datetime) -> float:
    """Approximate equation of time, in minutes."""
    day_number = dt.timetuple().tm_yday
    b = math.radians(360 / 365 * (day_number - 81))
    return 9.87 * math.sin(2 * b) - 7.53 * math.cos(b) - 1.5 * math.sin(b)


def true_solar_time(dt: datetime, longitude: float, offset: int = 8) -> tuple[datetime, float]:
    """Convert civil time to apparent solar time for the supplied longitude."""
    if not -180 <= longitude <= 180:
        raise ValueError("longitude must be between -180 and 180")
    central_meridian = offset * 15
    correction = 4 * (longitude - central_meridian) + equation_of_time_minutes(dt)
    return dt + timedelta(minutes=correction), correction


def day_ganzhi(dt: datetime, zi_hour: bool) -> str:
    effective = dt + timedelta(days=1) if zi_hour and dt.hour >= 23 else dt
    delta = (effective.date() - datetime(1900, 1, 1).date()).days
    return JIAZI[(delta + 10) % 60]


def month_ganzhi(dt: datetime, offset: int) -> tuple[str, str]:
    candidates = []
    for year in (dt.year - 1, dt.year):
        for name, (month, day, branch) in JIE.items():
            when = term_time(year, name, offset)
            if when <= dt:
                candidates.append((when, name, branch))
    when, term, branch = max(candidates)
    solar_year = dt.year - (1 if dt < term_time(dt.year, "立春", offset) else 0)
    year_gan = JIAZI[(solar_year - 4) % 60][0]
    start = {"甲": "丙", "己": "丙", "乙": "戊", "庚": "戊", "丙": "庚",
             "辛": "庚", "丁": "壬", "壬": "壬", "戊": "甲", "癸": "甲"}[year_gan]
    gan = GAN[(GAN.index(start) + MONTH_BRANCHES.index(branch)) % 10]
    return gan + branch, term


def hour_ganzhi(day: str, hour: int) -> str:
    branch = ZHI[((hour + 1) // 2) % 12]
    if hour == 23:
        branch = "子"
    starts = {"甲": "甲", "己": "甲", "乙": "丙", "庚": "丙", "丙": "戊",
              "辛": "戊", "丁": "庚", "壬": "庚", "戊": "壬", "癸": "壬"}
    gan = GAN[(GAN.index(starts[day[0]]) + ZHI.index(branch)) % 10]
    return gan + branch


def ten_god(day_stem: str, other_stem: str) -> str:
    day_element = GAN.index(day_stem) // 2
    other_element = GAN.index(other_stem) // 2
    same_polarity = GAN.index(day_stem) % 2 == GAN.index(other_stem) % 2
    if other_element == day_element:
        return "比肩" if same_polarity else "劫财"
    if other_element == (day_element + 1) % 5:
        return "食神" if same_polarity else "伤官"
    if other_element == (day_element + 2) % 5:
        return "偏财" if same_polarity else "正财"
    if other_element == (day_element - 2) % 5:
        return "七杀" if same_polarity else "正官"
    return "偏印" if same_polarity else "正印"


def pillar_details(pillar: str, day_stem: str, is_day: bool = False) -> dict:
    index = JIAZI.index(pillar)
    return {
        "pillar": pillar,
        "stem_ten_god": "日主" if is_day else ten_god(day_stem, pillar[0]),
        "hidden_stems": [
            {"stem": stem, "ten_god": ten_god(day_stem, stem)}
            for stem in HIDDEN_STEMS[pillar[1]]
        ],
        "nayin": NAYIN[index // 2],
    }


def nearest_jie(dt: datetime, offset: int, forward: bool) -> tuple[datetime, str]:
    candidates = []
    for year in range(dt.year - 1, dt.year + 2):
        for name in JIE:
            when = term_time(year, name, offset)
            if (forward and when > dt) or (not forward and when <= dt):
                candidates.append((when, name))
    return min(candidates) if forward else max(candidates)


def dayun_direction(year_gan: str, sex: str | None, direction: str | None) -> str | None:
    if direction is not None:
        if direction not in {"顺", "逆"}:
            raise ValueError("direction must be 顺 or 逆")
        return direction
    if sex is None:
        return None
    if sex not in {"男", "女"}:
        raise ValueError("sex must be 男 or 女")
    yang_year = GAN.index(year_gan) % 2 == 0
    return "顺" if (yang_year and sex == "男") or (not yang_year and sex == "女") else "逆"


def dayun(dt: datetime, month: str, year_gan: str, offset: int,
          sex: str | None = None, direction: str | None = None,
          count: int = 8) -> dict | None:
    resolved = dayun_direction(year_gan, sex, direction)
    if resolved is None:
        return None
    forward = resolved == "顺"
    boundary_time, boundary_name = nearest_jie(dt, offset, forward)
    interval = boundary_time - dt if forward else dt - boundary_time
    interval_days = interval.total_seconds() / 86400
    # Sect 2 minute conversion: 4320 birth-interval minutes = 1 luck year.
    # It is the minute-level form of 三天一年、一天四个月、一小时五天.
    interval_minutes = max(0, round(interval.total_seconds() / 60))
    years, remainder = divmod(interval_minutes, 4320)
    months, remainder = divmod(remainder, 360)
    days, remainder = divmod(remainder, 12)
    hours = remainder * 2
    start_year = dt.year + years
    start_month_index = dt.month - 1 + months
    start_year += start_month_index // 12
    start_month = start_month_index % 12 + 1
    start_day = min(dt.day, calendar.monthrange(start_year, start_month)[1])
    start_date = dt.replace(year=start_year, month=start_month, day=start_day)
    start_date += timedelta(days=days, hours=hours)
    month_index = JIAZI.index(month)
    step = 1 if forward else -1
    pillars = [JIAZI[(month_index + step * i) % 60] for i in range(1, count + 1)]
    return {
        "direction": resolved,
        "boundary_term": boundary_name,
        "boundary_time": boundary_time.isoformat(timespec="seconds"),
        "interval_days": round(interval_days, 6),
        "start_age": {"years": years, "months": months, "days": days, "hours": hours,
                      "decimal_years": round(interval_days / 3, 6)},
        "estimated_start_date": start_date.isoformat(timespec="seconds"),
        "pillars": pillars,
        "conversion": "三天折一年；一天折四个月；一小时约折五天"
    }


def chart(dt: datetime, offset: int = 8, zi_hour: bool = True,
          longitude: float | None = None, sex: str | None = None,
          direction: str | None = None, dayun_count: int = 8) -> dict:
    if dt.tzinfo is not None:
        raise ValueError("datetime must be naive local civil time; use utc_offset for the zone")
    if not -12 <= offset <= 14:
        raise ValueError("UTC offset must be between -12 and 14")
    if dayun_count < 1:
        raise ValueError("dayun_count must be positive")
    solar_dt, correction = (true_solar_time(dt, longitude, offset)
                            if longitude is not None else (dt, None))
    # Policy: year/month and luck-cycle boundaries use local civil time at the
    # supplied UTC offset (the mainstream calendar convention). True solar
    # time is reserved for day/hour when a longitude is supplied.
    boundary_dt = dt
    year = dt.year - (1 if dt < term_time(dt.year, "立春", offset) else 0)
    month, month_boundary = month_ganzhi(dt, offset)
    day = day_ganzhi(solar_dt, zi_hour)
    year_pillar = JIAZI[(year - 4) % 60]
    warnings = []
    all_boundaries = []
    for boundary_year in range(dt.year - 1, dt.year + 2):
        all_boundaries.extend((abs((dt - term_time(boundary_year, name, offset)).total_seconds()), name)
                              for name in JIE)
    distance, nearest_name = min(all_boundaries)
    if distance <= 48 * 3600:
        warnings.append(f"出生时刻距{nearest_name}不足48小时，须用权威历书复核月柱边界")
    if longitude is None:
        warnings.append("未提供出生地经度，时柱未作真太阳时校正")
    else:
        # If civil and apparent solar clocks fall on opposite sides of a term,
        # make the convention visible so callers can independently verify it.
        for boundary_year in range(dt.year - 1, dt.year + 2):
            for name in JIE:
                term = term_time(boundary_year, name, offset)
                civil_side = dt >= term
                solar_side = solar_dt >= term
                if civil_side != solar_side:
                    warnings.append(
                        f"真太阳时校正使出生时刻跨越{name}边界，日/时柱与年/月柱节气归属可能不一致，须用权威历书复核"
                    )
                    break
            else:
                continue
            break
    if not 1900 <= dt.year <= 2100:
        warnings.append("日期超出1900-2100回归测试范围")
    if sex is not None or direction is not None:
        warnings.append("起运时刻为传统换算近似值，节气模型误差可能使结果相差约一天")
    result = {
        "input_civil_time": dt.isoformat(timespec="seconds"),
        "true_solar_time": solar_dt.isoformat(timespec="seconds") if longitude is not None else None,
        "solar_time_correction_minutes": round(correction, 3) if correction is not None else None,
        "policy": {"year_boundary": "lichun", "day_boundary": "zi-hour" if zi_hour else "midnight",
                   "timezone_offset": offset, "solar_term_model": "meeus-low-precision-v1",
                   "true_solar_time": longitude is not None,
                   "year_month_boundary_time_basis": "civil-time",
                   "day_hour_time_basis": "true-solar-time" if longitude is not None else "civil-time"},
        "year": year_pillar,
        "month": month,
        "month_boundary": month_boundary,
        "day": day,
        "hour": hour_ganzhi(day, solar_dt.hour),
        "dayun": dayun(boundary_dt, month, year_pillar[0], offset, sex, direction, dayun_count),
        "warnings": warnings
    }
    result["details"] = {
        name: pillar_details(result[name], day[0], name == "day")
        for name in ("year", "month", "day", "hour")
    }
    result["xunkong"] = XUNKONG[JIAZI.index(day) // 10]
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="离线计算四柱基础干支")
    parser.add_argument("datetime", help="本地时间，例如 1990-05-15T14:30:00")
    parser.add_argument("--utc-offset", type=int, default=8)
    parser.add_argument("--midnight-day", action="store_true", help="采用午夜换日而非子初换日")
    parser.add_argument("--longitude", type=float, help="出生地经度；提供后校正真太阳时")
    parser.add_argument("--sex", choices=("男", "女"), help="按传统规则计算大运顺逆")
    parser.add_argument("--direction", choices=("顺", "逆"), help="显式指定大运方向，优先于性别")
    parser.add_argument("--dayun-count", type=int, default=8, help="输出的大运柱数量，默认8")
    args = parser.parse_args()
    if "T" not in args.datetime and " " not in args.datetime:
        parser.error("datetime must include a known birth time; date-only input cannot produce an hour pillar")
    dt = datetime.fromisoformat(args.datetime)
    value = chart(dt, args.utc_offset, not args.midnight_day, args.longitude,
                  args.sex, args.direction, args.dayun_count)
    print(json.dumps(value, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
