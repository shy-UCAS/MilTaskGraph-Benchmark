import json

# 用 Python 的字典列表构建，可以尽情使用三引号写多行文本
tasks_easy = [
    {
        "difficulty": "easy",
        "description": """
蓝方编队1从基地出发，首先飞往hq_mark1执行突破任务，
完成后继续飞往hq_mark2执行第二次突破。
编队2从基地出发，首先飞往hq_mark3执行突破，
随后飞往hq_mark4完成最后的打击。
两个编队各自独立行动，互不干扰。
"""
    },
    {
        "difficulty": "easy",
        "description": """
蓝方分为两个编队。编队1从北面基地出发飞往集结点M1，
编队2从南面基地出发飞往集结点M1。
两个编队在M1完成会合后，联合对红方指挥所HQ发起突破。
"""
    },
    {
        "difficulty": "easy",
        "description": """
蓝方编队A从西侧出发飞往汇合点P1，编队B从东侧出发飞往汇合点P1。
两个编队在P1集结后形成联合编队，先突破红方前沿阵地hq_mark1，
再突破纵深目标hq_mark2。
"""
    },
    {
        "difficulty": "easy",
        "description": """
蓝方兵力分为两路。编队1从基地B1出发，依次突破hq_mark1和hq_mark2。
编队2从基地B2出发，依次突破hq_mark3和hq_mark4。
两路编队同时行动，各自独立完成各自的打击任务。
"""
    },
    {
        "difficulty": "easy",
        "description": """
蓝方编队1首先迂回侦查hq_mark1，完成后直接突破hq_mark2。
编队2从基地B2出发，直接突破hq_mark3。
两个编队各自完成独立的任务后，在hq_mark4会合，联合对hq_mark5发起最后的突破。
"""
    }
]

task_medium = [
    {
        "difficulty": "medium",
        "description": """
蓝方分为三个编队。编队1和编队2从北面两个方向接近红方阵地hq_mark1，
负责消耗红方防御力量。如果红方投入超过20架无人机应对威胁，
编队3立即从南面出击，直扑红方指挥所hq_mark2。
"""
    },
    {
        "difficulty": "medium",
        "description": """
蓝方三个编队分别从西面、北面、东面三个方向出发，
对红方目标hq_mark1实施三面夹击。三个编队必须同时抵达hq_mark1发起攻击，
以确保红方无法集中力量逐一拦截。
"""
    },
    {
        "difficulty": "medium",
        "description": """
蓝方编队1从基地B1出发飞往集结点M1，编队2从基地B2出发飞往集结点M1。
两个编队在M1会合后形成联合编队，共同突破hq_mark1，然后突破hq_mark2。
编队3全程独立行动，从基地B3出发依次突破hq_mark3和hq_mark4。
"""
    },
    {
        "difficulty": "medium",
        "description": """
蓝方四个编队各自独立执行前期任务。编队1突破hq_mark1，编队2突破hq_mark2，
编队3突破hq_mark3，编队4突破hq_mark4。四个编队完成各自任务后，
全部前往集结点hq_mark5汇合，汇合完毕后所有编队一起飞往hq_mark6执行最终打击。     
"""
    },
    {
        "difficulty": "medium",
        "description": """
蓝方分为两个编队。编队1从基地出发飞往目标区域附近的待命点W1，
在W1上空盘旋等待，等待编队2执行完任务。
编队2从另一基地出发独立执行对hq_mark2的突破打击任务，执行完毕之后通知编队1前往hq_mark2执行侦查打击效果。
"""
    }
]

# 自动生成格式完美的 JSON 文件
with open('my_samples/medium_instructions_raw.json', 'w', encoding='utf-8') as f:
    # ensure_ascii=False 保证中文字符能正常显示，不变成 \uXXXX
    # indent=4 保证输出的 JSON 有漂亮的缩进格式
    json.dump(task_medium, f, ensure_ascii=False, indent=4)

print("文件已成功生成！")