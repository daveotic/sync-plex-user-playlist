FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt requirements.txt
RUN pip install -r requirements.txt
COPY syncuserplaylist/ syncuserplaylist/
CMD ["python", "-u","syncuserplaylist/run.py"]
