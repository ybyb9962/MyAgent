import json
import re
import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from typing import Dict, List, Optional, Callable
import ollama
from config.config import AGENT_MODEL, OLLAMA_HOST, NUM_CTX, TEMPERATURE, WEATHER_API_KEY, WEATHER_API_HOST
from tools import WeatherTool, CalculatorTool, DateTimeTool


class SimpleAgent:
    """
    ReAct风格Agent
    思考(Thought) -> 行动(Action) -> 观察(Observation) -> 回答
    """
    
    def __init__(
        self,
        weather_api_key: Optional[str] = None,
        weather_api_host: Optional[str] = None,
        verbose: bool = False,
    ):
        self.model = AGENT_MODEL
        self.verbose = verbose
        weather_api_key = WEATHER_API_KEY if weather_api_key is None else weather_api_key
        weather_api_host = WEATHER_API_HOST if weather_api_host is None else weather_api_host
        self.tools = {
            "weather": WeatherTool(weather_api_key, weather_api_host),
            "calculator": CalculatorTool(),
            "datetime": DateTimeTool()
        }
        self.memory: List[Dict] = []  # 对话历史
        
    def get_system_prompt(self) -> str:
        """系统提示词，定义Agent角色和工具"""
        return """你是一个智能助手，可以调用工具帮助用户。

可用工具：
1. weather(city, date) - 查询天气
   - 参数city: 城市名，如"重庆"、"北京"
   - 参数date: 日期，可选"今天"/"明天"/"后天"，默认"今天"
   - 返回: 温度、天气状况、湿度、风力、生活指数

2. calculator(expression) - 数学计算
   - 参数expression: 数学表达式，如"25*4+10"
   - 返回: 计算结果
3. datetime(method, param) - 时间日期工具
   - method: "now" / "date_info" / "countdown"
   - param: 对应参数（now 可留空；date_info 传 "今天"/"明天"/"昨天"或"YYYY-MM-DD"；countdown 传 "YYYY-MM-DD"）
规则：
- 分析用户需求，选择合适工具
- 如果需要天气信息，调用weather工具
- 如果需要计算，调用calculator工具
- 工具返回后，整合信息，用自然语言回答
- 回答要简洁友好，包含关键信息

请按以下格式响应：
Thought: 你的思考过程
Action: 工具名(参数)
或
Final Answer: 最终回答

示例：
用户：北京明天天气怎么样？
Thought: 用户查询北京明天天气，需要调用weather工具
Action: weather("北京", "明天")

用户：25乘以4加10等于多少？
Thought: 用户需要计算，调用calculator工具
Action: calculator("25*4+10")

用户：现在几点了
Thought: 用户需要当前时间，调用datetime工具
Action: datetime("now")

用户：今天是星期几
Thought: 用户需要今天日期信息，调用datetime工具
Action: datetime("date_info", "今天")

用户：距离2026年春节还有多少天
Thought: 用户需要倒计时，调用datetime工具
Action: datetime("countdown", "2026-02-17")

用户：你好
Thought: 用户打招呼，不需要工具
Final Answer: 你好！有什么可以帮你的吗？
"""
    
    def parse_action(self, text: str) -> Optional[tuple]:
        """解析模型输出的Action"""
        # 匹配 Action: 工具名(参数)
        action_match = re.search(r"Action:\s*(\w+)\((.*?)\)", text)
        if action_match:
            tool_name = action_match.group(1)
            params_str = action_match.group(2)
            
            # 解析参数
            params = []
            # 匹配引号内的字符串
            str_matches = re.findall(r'"([^"]*)"', params_str)
            if str_matches:
                params.extend(str_matches)
            else:
                # 匹配数字
                params = [p.strip() for p in params_str.split(",") if p.strip()]
            
            return tool_name, params
        
        return None
    
    def parse_final_answer(self, text: str) -> Optional[str]:
        """解析模型输出的最终回答"""
        final_match = re.search(r"Final Answer:\s*(.+)", text, re.DOTALL)
        if final_match:
            return final_match.group(1).strip()
        return None
    
    def execute_tool(self, tool_name: str, params: List[str]) -> str:
        """执行工具"""
        if tool_name not in self.tools:
            return f"错误：未知工具 '{tool_name}'"
        
        tool = self.tools[tool_name]
        
        try:
            if tool_name == "weather":
                city = params[0] if len(params) > 0 else "北京"
                date = params[1] if len(params) > 1 else "今天"
                result = tool.query(city, date)
                return json.dumps(result, ensure_ascii=False)
            
            elif tool_name == "calculator":
                expr = params[0] if len(params) > 0 else "0"
                result = tool.calculate(expr)
                return result
            
            else:
                return "错误：工具未实现"
                
        except Exception as e:
            return f"工具执行错误: {str(e)}"
    
    def think(self, user_input: str, observation: str = "") -> str:
        """调用LLM进行思考"""
        # 构造提示词
        system_prompt = self.get_system_prompt()
        
        history = ""
        if self.memory:
            history = "\n".join([
                f"用户：{m['user']}\n助手：{m['assistant']}" 
                for m in self.memory[-3:]  # 只保留最近3轮
            ])
        
        if observation:
            # 有工具返回结果，需要整合
            prompt = f"""{system_prompt}

历史对话：
{history}

当前对话：
用户：{user_input}

工具返回结果：
{observation}

请根据工具结果，生成最终回答。
Thought:"""
        else:
            # 首次思考，决定用什么工具
            prompt = f"""{system_prompt}

历史对话：
{history}

当前对话：
用户：{user_input}
Thought:"""
        
        # 调用Ollama
        try:
            response = ollama.generate(
                model=self.model,
                prompt=prompt,
                options={
                    "temperature": TEMPERATURE,
                    "num_ctx": NUM_CTX,
                    "stop": ["Observation:", "用户："]  # 停止词
                }
            )
            return response['response'].strip()
        except Exception as e:
            return f"模型调用错误: {str(e)}"
    
    def run(self, user_input: str, max_iterations: int = 3) -> str:
        if self.verbose:
            print(f"\n{'='*50}")
            print(f"用户：{user_input}")
            print(f"{'='*50}")
        
        iteration = 0
        observation = ""
        
        while iteration < max_iterations:
            iteration += 1
            
            if self.verbose:
                print(f"\n[思考 {iteration}]")
            thought = self.think(user_input, observation)
            if self.verbose:
                preview = thought if len(thought) <= 500 else f"{thought[:500]}..."
                print(f"模型输出：\n{preview}")
            
            # 解析Action
            action = self.parse_action(thought)
            if action:
                tool_name, params = action
                if self.verbose:
                    print(f"\n调用工具：{tool_name}({params})")
                
                # 执行工具
                result = self.execute_tool(tool_name, params)
                if self.verbose:
                    preview = result if len(result) <= 300 else f"{result[:300]}..."
                    print(f"工具返回：{preview}")
                
                # 关键：代码直接组织答案，不让模型瞎编
                if tool_name == "calculator":
                    # 直接返回计算结果
                    answer = f"计算{params[0]}的结果是{result.replace('结果：', '')}"
                    if self.verbose:
                        print(f"\n最终回答：{answer}")
                    self.memory.append({"user": user_input, "assistant": answer})
                    return answer
                
                elif tool_name == "weather":
                    # 解析天气JSON，代码组织语言
                    try:
                        data = json.loads(result)
                        if data.get("success"):
                            answer = self._format_weather(data)
                        elif data.get("mock"):
                            answer = f"【模拟数据】{data['data']}"
                        else:
                            answer = f"查询失败：{data.get('error', '未知错误')}"
                    except:
                        answer = f"天气数据解析失败：{result[:100]}"
                    
                    if self.verbose:
                        print(f"\n最终回答：{answer}")
                    self.memory.append({"user": user_input, "assistant": answer})
                    return answer
                elif tool_name == "datetime":
                    # 解析方法名和参数
                    method = params[0] if len(params) > 0 else "now"
                    method_param = params[1] if len(params) > 1 else ""
                    
                    dt_tool = self.tools["datetime"]
                    
                    if method == "now":
                        data = dt_tool.now()
                        answer = f"现在是{data['date']} {data['time']}，{data['weekday_cn']}"
                    
                    elif method == "date_info":
                        data = dt_tool.date_info(method_param)
                        if "error" in data:
                            answer = data["error"]
                        else:
                            weekend = "是周末" if data["is_weekend"] else f"还有{data['days_until_weekend']}天到周末"
                            answer = f"{data['date']}是{data['weekday']}，{weekend}，今年的第{data['day_of_year']}天"
                    
                    elif method == "countdown":
                        data = dt_tool.countdown(method_param)
                        if "error" in data:
                            answer = data["error"]
                        else:
                            if data["is_past"]:
                                answer = f"{data['target_date']}已经过去了{abs(data['days'])}天"
                            else:
                                answer = f"距离{data['target_date']}还有{data['days']}天"
                    else:
                        answer = f"未知的时间方法: {method}"
                    
                    if self.verbose:
                        print(f"\n最终回答：{answer}")
                    self.memory.append({"user": user_input, "assistant": answer})
                    return answer
            
            # 检查是否有Final Answer（非工具类问题）
            final_answer = self.parse_final_answer(thought)
            if final_answer:
                if self.verbose:
                    print(f"\n最终回答：{final_answer}")
                self.memory.append({
                    "user": user_input,
                    "assistant": final_answer
                })
                return final_answer
            
            # 既没有Action也没有Final Answer
            if iteration == max_iterations:
                break
        
        return "抱歉，无法理解您的需求。"

    def _format_weather(self, data: dict) -> str:
        """代码格式化天气数据，不让模型瞎编"""
        city = data["city"]
        date = data["date"]
        weather = data["weather"]
        temp_min = data["temp_min"]
        temp_max = data["temp_max"]
        wind = data["wind"]
        humidity = data["humidity"]
        
        # 生活指数
        indices = data.get("indices", {})
        wear = indices.get("3", {}).get("category", "未知")  # 穿衣
        uv = indices.get("5", {}).get("category", "未知")   # 紫外线
        sport = indices.get("8", {}).get("category", "未知") # 运动
        
        return (f"{city}{date}天气{weather}，气温{temp_min}°C-{temp_max}°C，"
                f"湿度{humidity}%，{wind}。"
                f"穿衣建议：{wear}，紫外线：{uv}，运动适宜度：{sport}。")


if __name__ == "__main__":
    agent = SimpleAgent(verbose=False)
    has_weather = bool(os.getenv("WEATHER_API_KEY") or WEATHER_API_KEY)
    weather_tip = "已启用" if has_weather else "未配置（会返回模拟数据）"
    print("交互模式已启动，输入 quit/exit/退出 结束。")
    print(f"天气功能：{weather_tip}")

    while True:
        try:
            user_input = input("\n你：").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已退出。")
            break

        if not user_input:
            continue
        if user_input.lower() in {"quit", "exit", "q"} or user_input == "退出":
            print("已退出。")
            break

        answer = agent.run(user_input)
        print(f"助手：{answer}")