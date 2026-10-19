"""程序入口：输入年份，生成一整年的择吉历法 PDF。"""
from . import pdf


def main():
    year_text = input("请输入你要查找的年份：").strip()
    try:
        year = int(year_text)
    except ValueError:
        print("年份必须是数字，请重新运行。")
        return None
    # 兄弟默认按「无兄弟」处理
    output = pdf.build_pdf(year, brother=False)
    print(f"✅ PDF 已生成：{output}")
    return output


if __name__ == "__main__":
    main()
