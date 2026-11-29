// ============================================================
// 择吉历法 · Jenkins 部署流水线（宿主机子节点 + docker compose）
//
// 前置：
//   1) Jenkins 任务用「Pipeline script from SCM」，SCM 指向本仓库 + 凭据 + master 分支
//   2) 子节点标签 yun-node（宿主机，能执行 docker / docker compose）
//   3) 触发在任务里勾 GitHub hook trigger for GITScm polling
//      （若无公网，可在 options 下自行加 triggers { pollSCM('H/5 * * * *') }）
//   4) /home/docker/zeji/.env 存放登录口令与 DeepSeek Key，不入库
//
// 注意：docker-compose.yml 的卷是 ./data、./logs，相对 compose 文件所在目录
//       （即 Jenkins 工作区）。若工作区不固定，数据会随工作区漂移；
//       需要固定数据位置时，把 ./data、./logs 软链到宿主机持久目录。
// ============================================================

pipeline {
    agent { label 'yun-node' }

    options {
        timestamps()
        disableConcurrentBuilds()                        // 防止两次构建同时 stop 同一个容器
        buildDiscarder(logRotator(numToKeepStr: '10'))    // 只留最近 10 次日志
    }

    environment {
        APP_NAME = 'zeji'
        ENV_SRC  = '/home/docker/zeji/.env'
    }

    stages {
        stage('拉取代码') {
            steps {
                checkout scm
            }
        }

        stage('准备环境文件') {
            steps {
                sh '''
                    if [ -f "${ENV_SRC}" ]; then
                        cp "${ENV_SRC}" ./.env
                        echo "✓ .env 已拷贝"
                    else
                        echo "⚠️  .env 不存在，使用仓库内默认配置"
                    fi
                    ls -l .env 2>/dev/null || echo "(无 .env 文件)"
                '''
            }
        }

        stage('停止旧容器') {
            steps {
                sh '''
                    docker stop ${APP_NAME} 2>/dev/null || true
                    docker rm   ${APP_NAME} 2>/dev/null || true
                    echo "旧容器已清理（不存在则忽略）"
                '''
            }
        }

        stage('构建并启动') {
            steps {
                sh 'docker compose up -d --build'
            }
        }

        stage('状态检查') {
            steps {
                sh '''
                    docker compose ps
                    sleep 3
                    status=$(docker inspect -f '{{.State.Status}}' ${APP_NAME} 2>/dev/null || echo missing)
                    echo "容器状态: ${status}"
                    if [ "${status}" != "running" ]; then
                        echo "❌ 容器未运行，导出日志："
                        docker compose logs --tail=80 || true
                        exit 1
                    fi
                    echo "✅ 容器运行正常"
                '''
            }
        }
    }

    post {
        success {
            echo "✅ zeji 部署成功，构建号 #${BUILD_NUMBER}"
        }
        failure {
            sh '''
                docker compose ps || true
                echo "---- 最近 80 行日志 ----"
                docker compose logs --tail=80 || true
            '''
        }
        always {
            echo "构建结束，结果：${currentBuild.currentResult}"
        }
    }
}
