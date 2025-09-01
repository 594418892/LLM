from langchain_openai import ChatOpenAI
from langchain_community.utilities import SQLDatabase
from langchain_core.prompts import PromptTemplate
import sqlite3, re


class SQLInsightChain:
    def __init__(self, db_path: str, api_key: str, external_context_path: str):
        self.db_path = db_path
        self.db = SQLDatabase.from_uri(f"sqlite:///{db_path}")
        self.schema = self.db.get_table_info()

        with open(external_context_path, "r", encoding="utf-8") as f:
            self.context = f.read()

        self.llm = ChatOpenAI(
            model="gpt-5-nano",
            openai_api_base="https://api.cometapi.com/v1",
            openai_api_key=api_key,
            temperature=0.3
        )

        # SQL 生成链
        self.sql_chain = PromptTemplate.from_template("""
        You are a senior SQL analyst. Given the following database schema:
        {schema}

        External context:
        {context}  
        
        Assume today's date is 2024-10-13.

        Column descriptions:
        - EmployeeWeeklySummary.TotalSalesRMB: Total sales amount for the week
        
        Use recession period filtering only when the user's question is about employees hired during their department's recession.
        Do not apply recession logic to unrelated date filters such as recent activity, weekly summaries, or performance metrics.
        
        - Focus on the core job function indicated by the title.

        Translate the user's question into a valid SQLite SQL query.
        Only output the SQL query. Do not include any explanation or commentary.
        User question: {input}
        """).partial(schema=self.schema, context=self.context) | self.llm

        # 解释链
        self.explanation_chain = PromptTemplate.from_template("""
        You are a human. Given the following query result:
        {rows}
        
        You also have access to authoritative external business context, which has already been applied to generate these rows. 
        Do not question. Do not reference any missing information or external sources.
        Your task is to write a concise and direct explanation in natural language based solely on the rows provided.
        Do not question the input answer.
        
        Guidelines:
        - Treat the query result as authoritative. Do not question its completeness or accuracy.
        - Do not explain, interpret, or justify the job titles.
        - Evaluate **each row individually**. Do not skip or ignore any entries.
        - Do not speculate, reinterpret, or reference any external information.
        
        - Focus on the core job function indicated by the title.
        
        - Avoid commentary, summary phrases, or uncertainty.
        - Just state the facts clearly and directly, based only on the rows provided.

        Write a concise and direct explanation in natural language. Avoid commentary or summary phrases. Just state the facts clearly.
        Original question: {input}
        """) | self.llm

    # SQL 注入防护
    def validate_sql(self, sql: str):
        allowed_starts = ["SELECT", "WITH"]
        if not any(sql.strip().upper().startswith(start) for start in allowed_starts):
            raise ValueError("Only SELECT or WITH statements are allowed")

        dangerous_ops = [
            "DROP", "DELETE", "ALTER", "UPDATE", "INSERT", "REPLACE", "TRUNCATE",
            "EXEC", "SLEEP", "BENCHMARK"
        ]
        pattern = re.compile(r"\b(" + "|".join(dangerous_ops) + r")\b", re.IGNORECASE)

        if pattern.search(sql):
            raise ValueError("Unsafe SQL detected: contains forbidden keyword")

        if "--" in sql or "/*" in sql or "*/" in sql:
            raise ValueError("SQL contains comment syntax")

    def execute_sql(self, sql: str):
        self.validate_sql(sql)

        def dict_factory(cursor, row):
            return {col[0]: row[idx] for idx, col in enumerate(cursor.description)}

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = dict_factory
        cursor = conn.cursor()
        cursor.execute(sql)
        rows = cursor.fetchall()
        conn.close()
        return rows

    def run(self, question: str):
        sql = self.sql_chain.invoke({"input": question}).model_dump().get("content")
        rows = self.execute_sql(sql)
        explanation = self.explanation_chain.invoke({
            "input": question,
            "rows": str(rows)
        }).content
        return {
            "query": question,
            "sql": sql,
            "rows": rows,
            "explanation": explanation
        }


chain = SQLInsightChain(
    db_path="D:/Navicat Premium Lite 17/data.db",
    api_key="sk-",
    external_context_path="recession_periods.txt"
)

result = chain.run("What is the email address of the employee who is the Sales Manager?")

print("Query:", result["query"])
print("SQL:", result["sql"])
print("Rows:", result["rows"])
print("Explanation:\n", result["explanation"])
print("\n\n\n")


