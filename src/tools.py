import os
import requests
import json
from datetime import datetime, timedelta
from typing import Dict, Optional


class WeatherTool:
    """天气查询工具 - 和风天气新版API"""
    
    def __init__(self, api_key: str, api_host: str = ""):
        self.api_key = api_key
        self.api_host = api_host or "https://nb65nnxnba.re.qweatherapi.com"
        
        # 城市查询（JWT认证）
        self.geo_url = f"{self.api_host}/geo/v2/city/lookup"
        # 实时天气
        self.weather_now_url = f"{self.api_host}/v7/weather/now"
        # 3天预报
        self.weather_3d_url = f"{self.api_host}/v7/weather/3d"
        # 生活指数
        self.indices_url = f"{self.api_host}/v7/indices/1d"
    
    def _get_headers(self) -> dict:
        """获取认证头"""
        token = self.api_key.encode('utf-8').decode('ascii','ignore')
        return {
            "Authorization": f"Bearer {token}"
        }
    
    def get_city_id(self, city_name: str) -> Optional[str]:
        """获取城市ID"""
        if not self.api_key:
            return None
        
        # URL编码城市名
        from urllib.parse import quote
        city_encoded = quote(city_name)
        
        params = {"location": city_encoded} 
        
        try:
            resp = requests.get(
                self.geo_url, 
                headers=self._get_headers(),
                params=params, 
                timeout=5
            )
            data = resp.json()
            print(f"城市查询返回: {data}")
            
            if data.get("code") == "200" and data.get("location"):
                return data["location"][0]["id"]
            elif data.get("code"):
                print(f"API错误码: {data.get('code')}")
                
        except Exception as e:
            print(f"获取城市ID失败: {e}")
        
        return None
    
    def query(self, city: str, date: str = "今天") -> Dict:
        """查询天气"""
        if not self.api_key:
            return {"error": "未配置天气API密钥", "mock": True, 
                    "data": f"模拟数据：{city}{date}晴天25°C"}
        
        city_id = self.get_city_id(city)
        if not city_id:
            # 尝试用硬编码ID
            city_ids = {
                "北京": "101010100", "上海": "101020100", "广州": "101280101",
                "深圳": "101280601", "重庆": "101040100", "成都": "101270101",
                "杭州": "101210101", "武汉": "101200101", "西安": "101110101",
                "南京": "101190101", "天津": "101030100",
            }
            city_id = city_ids.get(city)
            if not city_id:
                return {"error": f"找不到城市: {city}"}
        
        # 日期转换（0=今天，1=明天，2=后天）
        date_offset = {"今天": 0, "明天": 1, "后天": 2}
        offset = date_offset.get(date, 0)
        
        try:
            # 获取3天预报
            weather_params = {"location": city_id}
            weather_resp = requests.get(
                self.weather_3d_url,
                headers=self._get_headers(),
                params=weather_params,
                timeout=5
            )
            weather_data = weather_resp.json()
            print(f"天气API返回: {weather_data.get('code')}")  # 调试用
            
            if weather_data.get("code") != "200":
                # 尝试实时天气
                now_resp = requests.get(
                    self.weather_now_url,
                    headers=self._get_headers(),
                    params=weather_params,
                    timeout=5
                )
                now_data = now_resp.json()
                
                if now_data.get("code") == "200":
                    now = now_data["now"]
                    return {
                        "city": city,
                        "date": date,
                        "temp": now["temp"],
                        "weather": now["text"],
                        "humidity": now["humidity"],
                        "wind": f"{now['windDir']}{now['windScale']}级",
                        "success": True,
                        "source": "实时天气"
                    }
                else:
                    return {"error": f"获取天气失败: {weather_data.get('code')}"}
            
            # 解析3天预报
            daily = weather_data["daily"][offset]
            
            # 获取生活指数
            indices_params = {"location": city_id, "type": "3,5,6,8,9"}
            indices_resp = requests.get(
                self.indices_url,
                headers=self._get_headers(),
                params=indices_params,
                timeout=5
            )
            indices_data = indices_resp.json()
            
            indices = {}
            if indices_data.get("code") == "200":
                for item in indices_data.get("daily", []):
                    indices[item["type"]] = {
                        "name": item["name"],
                        "category": item["category"]
                    }
            
            return {
                "city": city,
                "date": date,
                "temp_max": daily["tempMax"],
                "temp_min": daily["tempMin"],
                "weather": daily["textDay"],
                "humidity": daily["humidity"],
                "wind": f"{daily['windDirDay']}{daily['windScaleDay']}级",
                "indices": indices,
                "success": True,
                "source": "3天预报"
            }
            
        except Exception as e:
            return {"error": f"查询异常: {str(e)}"}


class CalculatorTool:
    """计算器工具"""
    
    def calculate(self, expression: str) -> str:
        """安全计算"""
        allowed = set("0123456789+-*/(). ")
        if not all(c in allowed for c in expression):
            return "错误：包含非法字符"
        try:
            result = eval(expression)
            return f"结果：{result}"
        except Exception as e:
            return f"计算错误：{str(e)}"


class DateTimeTool:
    """时间日期工具"""

    _weekday_cn = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

    def now(self) -> Dict:
        dt = datetime.now()
        return {
            "datetime": dt.strftime("%Y-%m-%d %H:%M:%S"),
            "date": dt.strftime("%Y-%m-%d"),
            "time": dt.strftime("%H:%M:%S"),
            "weekday": dt.weekday(),  # Monday=0
            "weekday_cn": self._weekday_cn[dt.weekday()],
        }

    def date_info(self, date: str) -> Dict:
        dt = self._parse_date(date)
        if dt is None:
            return {"error": f"无法解析日期: {date}"}

        weekday = dt.weekday()
        is_weekend = weekday >= 5
        # 距离周末（周六）还有多少天；如果已是周末则为0
        days_until_weekend = 0 if is_weekend else (5 - weekday)

        return {
            "input": date,
            "date": dt.strftime("%Y-%m-%d"),
            "weekday": self._weekday_cn[weekday],
            "is_weekend": is_weekend,
            "days_until_weekend": days_until_weekend,
            "day_of_year": int(dt.strftime("%j")),
        }

    def countdown(self, target_date: str) -> Dict:
        dt_target = self._parse_date(target_date)
        if dt_target is None:
            return {"error": f"无法解析目标日期: {target_date}"}

        today = datetime.now().date()
        days = (dt_target.date() - today).days
        return {
            "target_date": dt_target.strftime("%Y-%m-%d"),
            "days": days,
            "is_past": days < 0,
        }

    def _parse_date(self, date: str) -> Optional[datetime]:
        if not date:
            return None
        date = date.strip()

        base = datetime.now()
        if date in {"今天", "今日"}:
            return base
        if date == "明天":
            return base + timedelta(days=1)
        if date == "后天":
            return base + timedelta(days=2)
        if date == "昨天":
            return base - timedelta(days=1)

        # 尝试解析 YYYY-MM-DD
        try:
            return datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            return None


# 测试
if __name__ == "__main__":
    # 测试计算器
    calc = CalculatorTool()
    print(calc.calculate("25 * 4 + 10"))
    
    # 测试天气（从环境变量读取 JWT Token）
    jwt_token = os.getenv("WEATHER_API_KEY", "eyJhbGciOiJFZERTQSIsImtpZCI6Iks2NUVBUlQ5SDIifQ.eyJzdWIiOiI0QktVSDNOSE4zIiwiaWF0IjoxNzczMDIxMjIwLCJleHAiOjE3NzMwMjQ4MjB9.xMZ_vrh-g2DNwJWtZny6RE79R6J1HcpXuDWG5Q-dnqaEU035zpNbi_9Qz34N2aCnVKwXMQVz9MlF_MfuFfPsDw")
    if jwt_token:
        weather = WeatherTool(jwt_token)
        result = weather.query("重庆", "明天")
        print(f"\n天气结果: {json.dumps(result, ensure_ascii=False, indent=2)}")
    else:
        print("\n未设置 WEATHER_API_KEY，跳过天气 API 测试。")

    # 测试时间工具
    dt = DateTimeTool()
    print("\n时间工具 now():", dt.now())