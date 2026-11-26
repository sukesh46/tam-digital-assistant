# AgentCore Runtime requires linux/arm64.
FROM public.ecr.aws/docker/library/python:3.12-slim

WORKDIR /app

COPY agent/requirements.txt /app/agent-requirements.txt
RUN pip install --no-cache-dir -r /app/agent-requirements.txt

# Application layout expected by imports: config/, agent/, skills/
COPY config /app/config
COPY agent /app/agent
COPY skills /app/skills

ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

EXPOSE 8080
CMD ["python", "-m", "agent.app"]
