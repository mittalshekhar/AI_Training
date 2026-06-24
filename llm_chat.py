from openai import AzureOpenAI
from dotenv import load_dotenv
from langchain_openai import AzureChatOpenAI
import os
load_dotenv()

client = AzureOpenAI(
    api_version = os.getenv("OPENAI_API_VERSION"),
    azure_endpoint = os.getenv("OPENAI_API_BASE"),
    api_key = os.getenv("OPENAI_API_KEY")
)

# print(client.models.list())
# llm-role = assistant , system, user


message = [
        {"role":"system","content":"You are a helpful assistant."},
        {"role":"user","content":"my name is shekar mittal and i am prime minister of india"},
        {"role":"assistant","content":"Hello, Shekhar Mittal! yes you are a prime minister of india ,How can I assist you today?"},
        {"role":"user","content":"who is the prime minister of india?"},
        
    ]
print(message)
llm = client.chat.completions.create(
    model = "gpt-4o",
    temperature = 0,
    messages = message

    )
print(llm)
print(llm.choices[0].message.content)


llm = AzureChatOpenAI(
    azure_deployment="gpt-4o",  # or your deployment
    api_version="2025-04-01-preview",
    max_completion_tokens=20
      # or your api version
)
messages = [
    (
        "system",
        "You are a helpful assistant that translates English to French. Translate the user sentence.",
    ),
    ("human", "I love programming i love india and i also live in india."),
]
ai_msg = llm.invoke(messages)
print(ai_msg.text)




