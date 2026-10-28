// ============================================================
// 择吉历法 CI/CD：GitHub push -> Jenkins -> 构建镜像 -> 替换容器
//
// 触发方式二选一（都在 Jenkins 任务里配，见 docs/JENKINS_CI.md）：
//   1) GitHub Webhook：Jenkins 需要有公网地址（推荐，push 后秒级触发）
//   2) 轮询 SCM（本文件已默认开启，每 5 分钟一次）：Jenkins 无需公网
//
// 首次在 Jenkins 里用「Pipeline script from SCM」载入本文件时，
// 任务配置里的 SCM 填：https://github.com/xxyan0604/zeji.git + 凭据 + master 分支
// ============================================================

pipeline {
    // 构建跑在哪个节点：
    //   host      = 宿主机 SSH 子节点（推荐，见 docs/JENKINS_CI.md 方案 D）
    //   built-in  = Jenkins 自己（需要容器挂了 docker.sock，见文档 0.5 节）
    //   any       = 随便哪个都行
    agent { label "${params.AGENT_LABEL}" }

    options {
        timestamps()
        timeout(time: 30, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '30'))
        disableConcurrentBuilds()          // 禁止并发，避免两个构建抢同一个容器
    }

    parameters {
        string(name: 'AGENT_LABEL', defaultValue: 'host',
               description: '执行节点：宿主机子节点填 host；没建子节点就填 built-in 或 any')
        booleanParam(name: 'RUN_TESTS', defaultValue: true,
                     description: '构建前跑单元测试（缺依赖时自动跳过，不阻断）')
        booleanParam(name: 'REBUILD_VENDOR', defaultValue: false,
                     description: '强制在线重建 vendor/（忽略服务器缓存，慢）')
        booleanParam(name: 'DEPLOY', defaultValue: true,
                     description: '构建完成后替换线上容器；取消则只构建镜像')
    }

    triggers {
        // 兜底：Jenkins 无公网时用轮询。若已配好 Webhook 可删掉这行，
        // 否则两者并存无害（Webhook 触发的构建也会正常跑）。
        pollSCM('H/5 * * * *')
    }

    environment {
        IMAGE_NAME     = 'zeji'
        CONTAINER_NAME = 'zeji'
        APP_DIR        = '/opt/zeji/app'      // 部署目录（数据、日志、zeji.env）
        VENDOR_CACHE   = '/opt/zeji/vendor'   // vendor 缓存，避免每次重新下载
        HOST_PORT      = '8000'
        DEB_MIRROR     = 'https://mirrors.tuna.tsinghua.edu.cn/debian'
        PIP_INDEX_URL  = 'https://pypi.tuna.tsinghua.edu.cn/simple'
        PYTHONWARNINGS = 'ignore'
    }

    stages {

        stage('检出代码') {
            steps {
                // 用任务里配置的 SCM + 凭据（私有仓库的 PAT 就配在那里）
                checkout scm
                script {
                    env.GIT_SHA = sh(script: 'git rev-parse --short=7 HEAD',
                                     returnStdout: true).trim()
                    env.IMAGE_TAG = "${env.BUILD_NUMBER}-${env.GIT_SHA}"
                    echo "构建 ${env.IMAGE_NAME}:${env.IMAGE_TAG}  (commit ${env.GIT_SHA})"
                }
            }
        }

        stage('单元测试') {
            when { expression { params.RUN_TESTS } }
            steps {
                sh 'bash deploy/run_tests.sh'
            }
        }

        stage('准备离线构建资源') {
            steps {
                // vendor/ 不入库（38MB 二进制），这里从服务器缓存补齐；
                // 缓存也没有就在线生成。缺失会导致 docker build 的 COPY 失败。
                sh '''
                    REBUILD_VENDOR=${REBUILD_VENDOR:-false}
                    [ "$REBUILD_VENDOR" = "true" ] && export REBUILD_VENDOR=1 || export REBUILD_VENDOR=0
                    bash deploy/ensure_vendor.sh
                '''
            }
        }

        stage('构建镜像') {
            steps {
                sh '''
                    set -e
                    docker build \
                      --build-arg BUILD_DATE="$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
                      --build-arg VCS_REF="${GIT_SHA}" \
                      --label "org.opencontainers.image.revision=${GIT_SHA}" \
                      --label "org.opencontainers.image.created=$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
                      -t "${IMAGE_NAME}:${IMAGE_TAG}" \
                      -t "${IMAGE_NAME}:latest" .
                    docker images "${IMAGE_NAME}" --format '{{.Repository}}:{{.Tag}} {{.Size}}'
                '''
            }
        }

        stage('部署') {
            when { expression { params.DEPLOY } }
            steps {
                sh 'bash deploy/deploy.sh'
            }
        }
    }

    post {
        success {
            script {
                def line = params.DEPLOY
                    ? "已发布 ${env.IMAGE_NAME}:${env.IMAGE_TAG}，容器 ${env.CONTAINER_NAME} 运行中"
                    : "镜像 ${env.IMAGE_NAME}:${env.IMAGE_TAG} 已构建（未部署）"
                echo "===== ${line} ====="
            }
        }
        failure {
            echo '===== 构建/部署失败，线上服务应保持在上一个可用版本 ====='
            sh 'docker ps --filter "name=zeji" || true'
        }
    }
}
