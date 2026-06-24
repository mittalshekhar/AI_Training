def main():
    print("Hello from ai-learning!")



if __name__ == "__main__":
    main()


# Emdpoint -- http://internal-llm-lab.equant.com/
# api-key -- sk-9K2W6s4eB6XDit8ewycjew



client = OpenAI(
    api_key="your-api-key",
    base_url="https://your-api-endpoint/v1"  # 👈 change this
)