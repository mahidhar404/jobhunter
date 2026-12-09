/* Deterministic skill / language / tool tags. No network, no LLM.
   Reads plain title + description plus structured arrays already on the job.
   Does not write jobs.db. Callers escape nothing themselves: HTML helpers
   escape here. */
(function (root) {
  "use strict";

  var CATEGORIES = [
    { key: "languages", label: "Languages", cls: "skill-lang" },
    { key: "frameworks", label: "Frameworks/Libraries", cls: "skill-fw" },
    { key: "tools", label: "Tools/Platforms", cls: "skill-tool" },
    { key: "cloud", label: "Cloud/DevOps", cls: "skill-cloud" },
    { key: "data", label: "Data/ML", cls: "skill-data" },
    { key: "detected", label: "Detected", cls: "skill-tool" },
    { key: "other", label: "Soft/Other", cls: "skill-other" },
  ];

  /* Longer / more specific patterns first where names overlap. */
  var LEXICON = [
    ["JavaScript", "languages", /\bJavaScript\b|\bJSX\b/i],
    ["TypeScript", "languages", /\bTypeScript\b/i],
    ["Python", "languages", /\bPython\b/i],
    ["Java", "languages", /\bJava(?!Script)\b/i],
    ["C++", "languages", /\bC\+\+/],
    ["C#", "languages", /\bC#/],
    ["SQL", "languages", /\bSQL\b/i],
    ["T-SQL", "languages", /\bT-SQL\b|\bTSQL\b/i],
    ["PL/SQL", "languages", /\bPL\/SQL\b/i],
    ["Scala", "languages", /\bScala\b/i],
    ["Kotlin", "languages", /\bKotlin\b/i],
    ["Go", "languages", /\bGolang\b/i],
    ["Rust", "languages", /\bRust\b/i],
    ["Ruby", "languages", /\bRuby\b/i],
    ["PHP", "languages", /\bPHP\b/],
    ["Swift", "languages", /\bSwift(?:UI)?\b/],
    ["MATLAB", "languages", /\bMATLAB\b/i],
    ["SAS", "languages", /\bSAS\b/],
    ["Perl", "languages", /\bPerl\b/i],
    ["Bash", "languages", /\bBash\b/i],
    ["PowerShell", "languages", /\bPowerShell\b/i],
    ["HTML", "languages", /\bHTML5?\b/],
    ["CSS", "languages", /\bCSS3?\b/],
    ["R", "languages", /\bRStudio\b|\bR language\b|\bR programming\b|\bprogramming in R\b|(?:Python|SQL|Scala|Java|SAS),\s*R\b|\bR,\s*(?:Python|SQL|Scala)\b|\b(?:using|with|in) R\b/i],
    ["React", "frameworks", /\bReact(?:\.js|JS)?\b(?!\s+to\b)|\breact(?:\.js|js)\b/i],
    ["Next.js", "frameworks", /\bNext\.js\b|\bNextJS\b/i],
    ["Vue", "frameworks", /\bVue(?:\.js)?\b/i],
    ["Angular", "frameworks", /\bAngular(?:JS)?\b/i],
    ["Svelte", "frameworks", /\bSvelte\b/i],
    ["Django", "frameworks", /\bDjango\b/i],
    ["Flask", "frameworks", /\bFlask\b/i],
    ["FastAPI", "frameworks", /\bFastAPI\b/i],
    ["Spring Boot", "frameworks", /\bSpring Boot\b/i],
    ["Node.js", "frameworks", /\bNode\.js\b|\bNodeJS\b|\bNode\s+JS\b/i],
    ["Express.js", "frameworks", /\bExpress\.js\b|\bExpressJS\b/i],
    ["Ruby on Rails", "frameworks", /\bRuby on Rails\b|\bRails\b/i],
    [".NET", "frameworks", /\.NET\b|\bdotnet\b/i],
    ["pandas", "frameworks", /\bpandas\b/i],
    ["NumPy", "frameworks", /\bNumPy\b/i],
    ["scikit-learn", "frameworks", /\bscikit-learn\b|\bsklearn\b/i],
    ["PyTorch", "frameworks", /\bPyTorch\b/i],
    ["TensorFlow", "frameworks", /\bTensorFlow\b/i],
    ["Keras", "frameworks", /\bKeras\b/i],
    ["XGBoost", "frameworks", /\bXGBoost\b/i],
    ["LightGBM", "frameworks", /\bLightGBM\b/i],
    ["Hugging Face", "frameworks", /\bHugging Face\b|\bHuggingFace\b/i],
    ["LangChain", "frameworks", /\bLangChain\b/i],
    ["spaCy", "frameworks", /\bspaCy\b/i],
    ["OpenCV", "frameworks", /\bOpenCV\b/i],
    ["jQuery", "frameworks", /\bjQuery\b/i],
    ["Redux", "frameworks", /\bRedux\b/i],
    ["Git", "tools", /\bGit\b/i],
    ["GitHub", "tools", /\bGitHub\b/i],
    ["GitLab", "tools", /\bGitLab\b/i],
    ["Linux", "tools", /\bLinux\b/i],
    ["Excel", "tools", /\bExcel\b/i],
    ["Tableau", "tools", /\bTableau\b/i],
    ["Power BI", "tools", /\bPower BI\b|\bPowerBI\b/i],
    ["Looker", "tools", /\bLooker\b/i],
    ["Jira", "tools", /\bJira\b/i],
    ["Confluence", "tools", /\bConfluence\b/i],
    ["AWS", "cloud", /\bAWS\b|\bAmazon Web Services\b/i],
    ["GCP", "cloud", /\bGCP\b|\bGoogle Cloud(?: Platform)?\b/i],
    ["Azure", "cloud", /\bAzure\b/i],
    ["Docker", "cloud", /\bDocker\b/i],
    ["Kubernetes", "cloud", /\bKubernetes\b|\bk8s\b/i],
    ["Terraform", "cloud", /\bTerraform\b/i],
    ["Ansible", "cloud", /\bAnsible\b/i],
    ["Jenkins", "cloud", /\bJenkins\b/i],
    ["GitHub Actions", "cloud", /\bGitHub Actions\b/i],
    ["Helm", "cloud", /\bHelm\b/i],
    ["Nginx", "cloud", /\bNginx\b/i],
    ["Datadog", "cloud", /\bDatadog\b/i],
    ["Prometheus", "cloud", /\bPrometheus\b/i],
    ["Grafana", "cloud", /\bGrafana\b/i],
    ["Machine Learning", "data", /\bMachine Learning\b|\bDeep Learning\b/i],
    ["NLP", "data", /\bNLP\b|\bNatural Language Processing\b/i],
    ["LLM", "data", /\bLLMs?\b|\bLarge Language Models?\b/i],
    ["Spark", "data", /\b(?:Apache\s+)?Spark\b(?!\s+(?:interest|joy|a|the)\b)/i],
    ["PySpark", "data", /\bPySpark\b/i],
    ["Hadoop", "data", /\bHadoop\b/i],
    ["Hive", "data", /\bApache Hive\b|\bHiveQL\b|\bHive\b/],
    ["Snowflake", "data", /\bSnowflake\b/i],
    ["BigQuery", "data", /\bBigQuery\b/i],
    ["Redshift", "data", /\bRedshift\b/i],
    ["Databricks", "data", /\bDatabricks\b/i],
    ["Airflow", "data", /\bAirflow\b/i],
    ["dbt", "data", /\bdbt\b/],
    ["Prefect", "data", /\bPrefect\b/i],
    ["Dagster", "data", /\bDagster\b/i],
    ["Kafka", "data", /\bKafka\b/i],
    ["PostgreSQL", "data", /\bPostgreSQL\b|\bPostgres\b/i],
    ["MySQL", "data", /\bMySQL\b/i],
    ["MongoDB", "data", /\bMongoDB\b/i],
    ["Redis", "data", /\bRedis\b/i],
    ["Elasticsearch", "data", /\bElasticsearch\b|\bOpenSearch\b/i],
    ["MLflow", "data", /\bMLflow\b/i],
    ["SageMaker", "data", /\bSageMaker\b/i],
    ["ETL", "data", /\bETL\b|\bELT\b/],
    ["Communication", "other", /\bcommunications?\b/i],
    ["Leadership", "other", /\bleadership\b/i],
    ["Mentoring", "other", /\bmentoring\b|\bmentorship\b/i],
    ["Collaboration", "other", /\bcollaboration\b/i],
    ["Stakeholder management", "other", /\bstakeholder management\b/i],
    ["Problem solving", "other", /\bproblem[- ]solving\b/i],
    /* Names absent from the lexicon above. Patterns are the frozen
       second-pass spans with train support of at least 3. */
    ["JSON", "languages", /\bJSON\b/],
    ["Spring", "frameworks", /\bSpring(?:\s+(?:Boot|Framework|MVC|Cloud|Data|Batch|Security))?\b/],
    ["Matplotlib", "frameworks", /\bMatplotlib\b/i],
    ["Plotly", "frameworks", /\bPlotly\b/i],
    ["JAX", "frameworks", /\bJAX\b/],
    ["LlamaIndex", "frameworks", /\bLlamaIndex\b|\bLlama Index\b/i],
    ["LangGraph", "frameworks", /\bLangGraph\b/i],
    ["GraphQL", "frameworks", /\bGraphQL\b/i],
    ["Slack", "tools", /\bSlack\b/],
    ["Salesforce", "tools", /\bSalesforce\b/i],
    ["SAP", "tools", /\bSAP\b/],
    ["ServiceNow", "tools", /\bServiceNow\b/i],
    ["SharePoint", "tools", /\bSharePoint\b/i],
    ["Outlook", "tools", /(?<!positive\s)(?<!career\s)(?<!market\s)(?<!economic\s)\b(?:Microsoft\s+)?Outlook\b(?!\s+on\b)/i],
    ["PowerPoint", "tools", /\bPowerPoint\b/i],
    ["OpenAI", "tools", /\bOpenAI\b/i],
    ["Anthropic", "tools", /\bAnthropic\b/i],
    ["REST", "tools", /\bREST\b|\bRESTful\b/],
    ["S3", "cloud", /\bS3\b|\bAmazon S3\b/],
    ["Lambda", "cloud", /\bLambda\b|\bAWS Lambda\b/],
    ["Azure DevOps", "cloud", /\bAzure DevOps\b/i],
    ["CloudFormation", "cloud", /\bCloudFormation\b/i],
    ["CI/CD", "cloud", /\bCI\s*\/\s*CD\b/i],
    ["CDK", "cloud", /\bAWS CDK\b|\bCDK\b/],
    ["Microservices", "cloud", /\bmicroservices?\b/i],
    ["Computer Vision", "data", /\bComputer Vision\b/i],
    ["Statistics", "data", /\bstatistics\b/i],
    ["Feature Engineering", "data", /\bfeature engineering\b/i],
    ["Time Series", "data", /\btime[- ]series\b/i],
    ["RAG", "data", /\bRAG\b|\bRetrieval[- ]Augmented Generation\b/],
    ["GPT", "data", /\bGPT(?:-\d(?:\.\d)?)?\b|\bChatGPT\b/],
    ["SQL Server", "data", /\bSQL Server\b|\bMSSQL\b|\bMS SQL\b/i],
    ["Delta Lake", "data", /\bDelta Lake\b/i],
    ["Vertex AI", "data", /\bVertex AI\b/i],
    ["Pinecone", "data", /\bPinecone\b/i],
    ["MLOps", "data", /\bMLOps\b/i],
    ["Prompt Engineering", "data", /\bprompt engineering\b/i],
    ["Generative AI", "data", /\bGenerative AI\b|\bGenAI\b/i],
    ["NoSQL", "data", /\bNoSQL\b/i],
    ["Fivetran", "data", /\bFivetran\b/i],
    ["Azure Data Factory", "data", /\bAzure Data Factory\b|\bData Factory\b/i],
    ["Synapse", "data", /\bSynapse\b/],
    ["Microsoft Fabric", "data", /\bMicrosoft Fabric\b/i],
    ["Neural Networks", "data", /\bneural networks?\b/i],
    ["Bedrock", "data", /\bBedrock\b/],
    /* Train-supported misses (support ≥ 2, not bare C) plus unambiguous
       integration products. Longer names stay ahead of their pieces. */
    ["Guidewire ClaimCenter", "tools", /\bGuidewire\s+ClaimCenter\b/],
    ["Guidewire PolicyCenter", "tools", /\bGuidewire\s+PolicyCenter\b/],
    ["Guidewire BillingCenter", "tools", /\bGuidewire\s+BillingCenter\b/],
    ["Integration Gateway", "tools", /\bIntegration\s+Gateway\b/],
    ["Guidewire Cloud", "tools", /\bGuidewire\s+Cloud\b/],
    ["ClaimCenter", "tools", /\bClaimCenter\b/],
    ["PolicyCenter", "tools", /\bPolicyCenter\b/],
    ["BillingCenter", "tools", /\bBillingCenter\b/],
    ["Guidewire", "tools", /\bGuidewire\b/],
    ["Semantic Kernel", "frameworks", /\bSemantic Kernel\b/i],
    ["Reinforcement Learning", "data", /\bReinforcement Learning\b/i],
    ["Azure Functions", "cloud", /\bAzure Functions\b/i],
    ["A/B Testing", "data", /\bA\s*\/\s*B\s+testing\b/i],
    ["VS Code", "tools", /\bVS Code\b|\bVSCode\b|\bVisual Studio Code\b/i],
    ["OpenTelemetry", "cloud", /\bOpenTelemetry\b|\bOTel\b/],
    ["CloudWatch", "cloud", /\bCloudWatch\b/i],
    ["OpenShift", "cloud", /\bOpenShift\b/i],
    ["Pub/Sub", "data", /\bPub\/Sub\b|\bPubSub\b/i],
    ["Dataflow", "data", /\bDataflow\b/],
    ["Transformers", "frameworks", /\bTransformers\b/],
    ["Playwright", "frameworks", /\bPlaywright\b/i],
    ["Seaborn", "frameworks", /\bSeaborn\b/i],
    ["AutoGen", "frameworks", /\bAutoGen\b/i],
    ["CrewAI", "frameworks", /\bCrewAI\b/i],
    ["vLLM", "frameworks", /\bvLLM\b/i],
    ["Kubeflow", "data", /\bKubeflow\b/i],
    ["Postman", "tools", /\bPostman\b/i],
    ["Qlik", "tools", /\bQlik(?:View| Sense)?\b/i],
    ["Serverless", "cloud", /\bServerless Framework\b|\bserverless\b/i],
    ["Event-driven", "tools", /\bevent[- ]driven\b/i],
    ["On-premise", "tools", /\bon-premise\b/i],
    ["On-premises", "tools", /\bon-premises\b/i],
    ["On-prem", "tools", /\bon-prem\b/i],
    ["Agile", "tools", /\bAgile\b/i],
    ["Scrum", "tools", /\bScrum\b/i],
    ["Kanban", "tools", /\bKanban\b/i],
    ["Windows", "tools", /\bWindows\b/],
    ["Unix", "tools", /\bUnix\b|\bUNIX\b/],
    ["SOAP", "tools", /\bSOAP\b/],
    ["XML", "languages", /\bXML\b/],
    ["YAML", "languages", /\bYAML\b|\bYML\b/],
    ["gRPC", "frameworks", /\bgRPC\b/],
    ["VBA", "languages", /\bVBA\b/],
    ["ML", "data", /\bML\b/],
    ["CUDA", "data", /\bCUDA\b/],
    ["IAM", "cloud", /\bIAM\b/],
    ["EC2", "cloud", /\bEC2\b/],
    ["EKS", "cloud", /\bEKS\b/],
    ["ECS", "cloud", /\bECS\b/],
    ["EMR", "data", /\bEMR\b/],
    ["RabbitMQ", "data", /\bRabbitMQ\b/i],
    ["DynamoDB", "data", /\bDynamoDB\b/i],
    ["Cassandra", "data", /\bCassandra\b/i],
    ["Informatica", "tools", /\bInformatica\b/i],
    ["Talend", "tools", /\bTalend\b/i],
    ["Airbyte", "data", /\bAirbyte\b/i],
  ];

  var ALIAS = {
    python: "Python",
    sql: "SQL",
    javascript: "JavaScript",
    typescript: "TypeScript",
    java: "Java",
    golang: "Go",
    go: "Go",
    "c++": "C++",
    "c#": "C#",
    react: "React",
    "react.js": "React",
    reactjs: "React",
    pytorch: "PyTorch",
    tensorflow: "TensorFlow",
    sklearn: "scikit-learn",
    "scikit-learn": "scikit-learn",
    pandas: "pandas",
    numpy: "NumPy",
    aws: "AWS",
    gcp: "GCP",
    azure: "Azure",
    docker: "Docker",
    kubernetes: "Kubernetes",
    k8s: "Kubernetes",
    snowflake: "Snowflake",
    airflow: "Airflow",
    dbt: "dbt",
    spark: "Spark",
    pyspark: "PySpark",
    postgres: "PostgreSQL",
    postgresql: "PostgreSQL",
    mysql: "MySQL",
    "power bi": "Power BI",
    powerbi: "Power BI",
    "node.js": "Node.js",
    nodejs: "Node.js",
    "machine learning": "Machine Learning",
    nlp: "NLP",
    llm: "LLM",
    git: "Git",
    github: "GitHub",
    linux: "Linux",
    tableau: "Tableau",
    excel: "Excel",
  };

  var NAME_CAT = {};
  for (var i = 0; i < LEXICON.length; i++) NAME_CAT[LEXICON[i][0]] = LEXICON[i][1];

  /* Case-sensitive Go, so "go to market" is not Go. */
  var GO_RE = /(?:^|[^A-Za-z])Go(?![A-Za-z])/;

  function emptyGroups() {
    return { languages: [], frameworks: [], tools: [], cloud: [], data: [], detected: [], other: [] };
  }

  function plainText(value, keepBreaks) {
    var s = String(value == null ? "" : value)
      .replace(/<script[\s\S]*?<\/script>/gi, " ")
      .replace(/<style[\s\S]*?<\/style>/gi, " ")
      .replace(/<br\s*\/?>/gi, "\n")
      .replace(/<\/(?:p|div|li|h[1-6]|tr|ul|ol)>/gi, "\n")
      .replace(/<[^>]+>/g, " ")
      .replace(/&nbsp;/gi, " ")
      .replace(/&amp;/gi, "&")
      .replace(/&lt;/gi, "<")
      .replace(/&gt;/gi, ">")
      .replace(/&quot;/gi, '"')
      .replace(/&#39;|&apos;/gi, "'");
    if (keepBreaks) {
      s = s.replace(/[^\S\n]+/g, " ").replace(/[ \t]*\n[ \t]*/g, "\n");
    } else {
      s = s.replace(/\s+/g, " ");
    }
    return s.trim();
  }

  function pushTag(groups, seen, name, cat) {
    var label = String(name || "").trim();
    if (!label || label.length > 48) return;
    var key = label.toLowerCase();
    if (seen[key]) return;
    if (!groups[cat]) cat = "other";
    if (groups[cat].length >= 24) return;
    var total = 0;
    for (var k in groups) total += groups[k].length;
    if (total >= 80) return;
    seen[key] = true;
    groups[cat].push(label);
  }

  function structuredTokens(input) {
    var keys = ["skill_tags", "skills", "tags", "technologies", "languages", "tools", "tech_stack"];
    var out = [];
    for (var i = 0; i < keys.length; i++) {
      var raw = input && input[keys[i]];
      var parts = [];
      if (Array.isArray(raw)) parts = raw;
      else if (typeof raw === "string") parts = raw.split(/[,;|•·\n]+/);
      for (var j = 0; j < parts.length; j++) {
        var bit = plainText(parts[j]).replace(/^[\s\-–—*]+/, "").trim();
        if (bit) out.push(bit);
      }
    }
    return out;
  }

  var REQ_HEAD = /^(?:[\s#*•·▪‣\-–—]+|\d+[.)]\s*)?(?:minimum\s+|basic\s+|required\s+|preferred\s+|key\s+|desired\s+|core\s+)?(?:qualifications|requirements|required skills|must[- ]haves?|what you(?:'|’)?ll need|skills(?:\s+(?:and|&)\s+(?:experience|qualifications))?)\b/i;
  var REQ_STOP = /^(?:[\s#*•·▪‣\-–—]+|\d+[.)]\s*)?(?:about(?:\s+us|\s+the\s+company)?|who we are|benefits|our (?:story|culture|mission|team)|what we offer|equal opportunity|the opportunity|responsibilities|what you(?:'|’)?ll do|compensation|who we|key responsibilities|job description)\b/i;
  var SOFT_CUE = /\b(?:must|required|requirements?|proficien(?:t|cy)|ability|able\s+to|strong|excellent|exceptional|outstanding|written|verbal|oral|interpersonal|skills?|demonstrated|proven)\b/i;

  function isReqHead(t) {
    if (!REQ_HEAD.test(t)) return false;
    var words = String(t).replace(/[^A-Za-z0-9'’]+/g, " ").trim().split(/\s+/).filter(Boolean);
    if (words.length <= 6) return true;
    return /:\s*\S/.test(t) && words.length <= 12;
  }

  function requirementsText(blob) {
    var lines = String(blob || "").split("\n");
    var on = false;
    var out = [];
    for (var i = 0; i < lines.length; i++) {
      var t = lines[i].trim();
      if (isReqHead(t)) {
        on = true;
        var rest = t.replace(/^[^:]*:\s*/, "");
        if (rest && rest !== t) out.push(rest);
        continue;
      }
      if (on && REQ_STOP.test(t)) {
        on = false;
        continue;
      }
      if (on) out.push(lines[i]);
    }
    return out.join("\n");
  }

  function softFluff(line, name) {
    var s = String(line || "");
    if (name === "Leadership" && /\bleadership\s+team\b|\bour\s+leadership\b|\bleadership\s+of\s+the\b|\bto\s+(?:the\s+|team,\s*)?leadership\b|\bleadership\s+and\s+stakeholders\b|\b(?:career|careers|networking opportunit(?:y|ies)|leadership center)\b/i.test(s)) return true;
    if (name === "Collaboration" && /\b(?:git|github|version control|collaborat(?:e|ion|ive)\s+(?:tools|platforms|software|suite))\b/i.test(s)) return true;
    return false;
  }

  function softListItem(line, re) {
    var item = new RegExp("(?:^|[,;|•·])\\s*" + re.source + "\\s*(?:$|[,;|•·.])", re.flags);
    return item.test(String(line || "").trim());
  }

  function softAllowed(blob, row) {
    var re = row[2];
    var name = row[0];
    var section = requirementsText(blob);
    if (!section) return false;
    var lines = section.split("\n");
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      var flags = String(re.flags || "").replace(/g/g, "");
      var probe = new RegExp(re.source, flags);
      var match = probe.exec(line);
      if (!match) continue;
      if (softFluff(line, name)) continue;
      var start = Math.max(0, match.index - 32);
      var end = Math.min(line.length, match.index + match[0].length + 24);
      var window = line.slice(start, end);
      if (SOFT_CUE.test(window) || softListItem(line, re)) return true;
    }
    return false;
  }

  function techAllowed(name, blob, re) {
    if (name === "Spring") {
      if (/\b(?:this|next|last)\s+spring\b/i.test(blob) && !/\bSpring\s+(?:Boot|Framework|MVC|Cloud|Data)\b/.test(blob)) {
        return false;
      }
      return /\bSpring\s+(?:Boot|Framework|MVC|Cloud|Data|Batch|Security)\b|\bJava\b[\s\S]{0,80}\bSpring\b|\bSpring\b[\s\S]{0,40}\bJava\b/i.test(blob);
    }
    if (name === "Spark") {
      if (!re.test(blob)) return false;
      if (/\b(?:Apache\s+)?Spark\b/i.test(blob) && /\b(?:PySpark|Spark\s+SQL|Apache\s+Spark)\b/i.test(blob)) return true;
      return re.test(blob);
    }
    return re.test(blob);
  }

  /* Discovery copies unseen tech-shaped spans out of the description.
     It does not invent labels and it does not read the job title. */
  var STOP = (function () {
    var words = (
      "a an the and or of for to in on with without within from into over under our your their you we they it this that these those " +
      "such as per via plus bonus strong excellent preferred required requirements qualification qualifications experience experiences " +
      "skills skill ability able proficient proficiency including using knowledge years year yrs yoe degree bachelor master phd mba candidate " +
      "responsibilities responsibility design development implementation support solutions solution systems system services service business " +
      "client clients enterprise cloud data software technical delivery planning reviews review analysis practices standards frameworks framework " +
      "integration integrations management project projects product products team teams leadership communication communications collaboration " +
      "mentoring mentorship stakeholder stakeholders work working environment environments across between other various multiple related similar " +
      "equivalent relevant proven solid deep hands end senior junior staff principal lead leader leaders good great best high low new old full " +
      "time part role job position opportunity company organization about who what how must should will can have has not only also well very " +
      "highly etc eg ie description summary location hybrid remote onsite benefits pay range salary notice visa sponsorship " +
      "engineer engineers developer developers scientist scientists analyst analysts architect architects manager managers consultant consultants " +
      "specialist specialists director directors intern interns associate officer owner owners coordinator " +
      "monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october november december " +
      "united states america india canada london york jersey california texas michigan seattle boston chicago austin denver atlanta francisco angeles " +
      "washington oregon ohio florida georgia virginia carolina massachusetts pennsylvania illinois colorado arizona " +
      "auburn dallas houston phoenix philadelphia diego jose antonio columbus charlotte indianapolis jacksonville memphis nashville portland baltimore milwaukee albuquerque tucson fresno sacramento mesa omaha raleigh miami tampa orlando minneapolis cleveland pittsburgh cincinnati louis woonsocket bloomfield irvine newark hills " +
      "engineering computer familiarity develop developing power machine intelligence generative partner advanced specific employee referral program policy building creating driving leading understanding responsible model models modeling internal external science deployed forward apis llm llms elt " +
      "please finance employment amazon infrastructure implement demonstrated collaborate information department applicants ordinance county chance employees marketing insurance candidates language recruiting establish equal opportunity employer disability disabilities veteran veterans protected status accommodation accommodations religion gender race color origin national sexual orientation identity individuals " +
      "mathematics himalayas neurips emnlp icml iclr cvpr acl aaai fabric dental sick inclusion agentic wellness vacation parental vancouver asia physics automation europe africa australia china japan singapore toronto paris berlin munich dublin " +
      "linkedin youtube facebook instagram twitter tiktok whatsapp google microsoft " +
      "key main talking starting turning pain root cause issue issues complex production successful strategic recommendation recommendations " +
      "direction closely participate discussions forum forums meeting meetings providing ensuring adherence coding third party external vendor " +
      "financial provider providers architecture end own customer customers contact call cost help operations operation command control " +
      "recommendation query storage search rules workflow game rendering analytics digital global corporate quality training science research " +
      "learning health medical next first second third people process processes tool tools technology technologies stack platform platforms " +
      "application applications including based related hands-on hands onsite offshore"
    ).split(/\s+/);
    var out = {};
    for (var i = 0; i < words.length; i++) if (words[i]) out[words[i]] = true;
    return out;
  })();

  var ACRO_DENY = {
    US: 1, USA: 1, UK: 1, EU: 1, UN: 1, HR: 1, IT: 1, EEO: 1, CEO: 1, CFO: 1, COO: 1, CTO: 1, CIO: 1, CISO: 1,
    VP: 1, SVP: 1, EVP: 1, PM: 1, AM: 1, CV: 1, JD: 1, OKR: 1, KPI: 1, PTO: 1, FAQ: 1, PDF: 1, DOC: 1, URL: 1, URI: 1,
    INC: 1, LLC: 1, LTD: 1, CORP: 1, AND: 1, OR: 1, THE: 1, FOR: 1, WITH: 1, OUR: 1, YOU: 1, ALL: 1, ANY: 1, NOT: 1,
    ARE: 1, WAS: 1, HAS: 1, HAD: 1, WHO: 1, HOW: 1, WHY: 1, WHAT: 1, WHEN: 1, FROM: 1, THIS: 1, THAT: 1, WILL: 1,
    CAN: 1, MAY: 1, MUST: 1, NEED: 1, TEAM: 1, ROLE: 1, JOB: 1, YRS: 1, YOE: 1, USD: 1, INR: 1, CAD: 1, EUR: 1, GBP: 1,
    NYC: 1, REMOTE: 1, HYBRID: 1, ONSITE: 1, FULL: 1, TIME: 1, PART: 1, ETC: 1, TBD: 1, NA: 1, ASAP: 1, RACI: 1,
    QA: 1, UAT: 1, BA: 1, PO: 1, SM: 1, SME: 1, SMES: 1, DEV: 1, OPS: 1, AI: 1, ML: 1, II: 1, III: 1, IV: 1, VI: 1, VII: 1, PII: 1, PHI: 1, ROI: 1, POCS: 1,
    PHD: 1, MBA: 1, BSC: 1, MSC: 1, C2C: 1, W2: 1, PST: 1, EST: 1, CST: 1, MST: 1, GMT: 1, UTC: 1, ID: 1, OK: 1,
    TX: 1, CA: 1, WA: 1, NY: 1, NJ: 1, FL: 1, GA: 1, IL: 1, MA: 1, PA: 1, OH: 1, MI: 1, NC: 1, VA: 1, CO: 1, AZ: 1,
    OR: 1, IN: 1, ON: 1, BC: 1, QC: 1, SF: 1, LA: 1, DC: 1, UK: 1, US: 1, HR: 1, IT: 1, PM: 1, AM: 1
  };

  var SUFFIX_RE = /^(?:Center|Centre|Gateway|Platform|Suite|Server|Hub|Studio|Engine|Lake|Warehouse|Factory|Fabric|Portal|Cloud|Queue)$/;
  var SUFFIX_BAD = {
    enterprise: 1, public: 1, private: 1, hybrid: 1, multi: 1, the: 1, our: 1, your: 1, on: 1, cloud: 1, data: 1,
    business: 1, technical: 1, software: 1, solution: 1, solutions: 1, service: 1, services: 1, customer: 1,
    customers: 1, contact: 1, call: 1, cost: 1, support: 1, help: 1, operations: 1, operation: 1, command: 1,
    control: 1, query: 1, storage: 1, search: 1, rules: 1, workflow: 1, game: 1, rendering: 1, analytics: 1,
    recommendation: 1, digital: 1, global: 1, corporate: 1, quality: 1, learning: 1, research: 1, science: 1,
    training: 1, health: 1, medical: 1, new: 1, old: 1, main: 1, best: 1, next: 1, high: 1, low: 1, full: 1, part: 1
  };

  function normRole(s) {
    return String(s || "")
      .toLowerCase()
      .replace(/\([^)]*\)/g, " ")
      .replace(/[^a-z0-9+.#\s]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function isRoleEcho(token) {
    var t = normRole(token);
    if (!t) return true;
    return /^(?:(?:senior|junior|staff|principal|lead|sr|jr|associate|applied)\s+)*(?:data|software|machine learning|ml|ai|genai|backend|frontend|full stack|full-stack|devops|platform|cloud|analytics|bi|research|database|prompt|mlops|etl|infra|infrastructure)?\s*(?:engineers?|developers?|scientists?|analysts?|architects?|managers?|consultants?|specialists?|researchers?|interns?)$/i.test(t);
  }

  function isJunkLabel(label) {
    var parts = String(label || "").split(/\s+/);
    if (!parts.length || !parts[0]) return true;
    if (isRoleEcho(label)) return true;
    if (parts.length >= 2 && /^(?:microsoft|google|amazon|apache|ibm)$/.test(parts[0].toLowerCase())) {
      return isJunkLabel(parts.slice(1).join(" "));
    }
    if (parts.length >= 2 && SUFFIX_RE.test(parts[parts.length - 1])) {
      var head = parts[0].toLowerCase();
      return !!(SUFFIX_BAD[head] || STOP[head]);
    }
    for (var i = 0; i < parts.length; i++) {
      var low = parts[i].toLowerCase();
      if (STOP[low]) return true;
      if (ACRO_DENY[parts[i].toUpperCase()]) return true;
    }
    return false;
  }

  function lexiconCovers(label) {
    var flags;
    for (var i = 0; i < LEXICON.length; i++) {
      flags = String(LEXICON[i][2].flags || "").replace(/g/g, "");
      if (new RegExp(LEXICON[i][2].source, flags).test(label)) return true;
    }
    return false;
  }

  function phrasePriority(phrase) {
    var parts = String(phrase || "").split(/\s+/);
    if (parts.length >= 2 && SUFFIX_RE.test(parts[parts.length - 1]) && !SUFFIX_BAD[parts[0].toLowerCase()] && !STOP[parts[0].toLowerCase()]) return 3;
    if (parts.length === 2 && /^[A-Z][a-z]{2,}$/.test(parts[0]) && /^[A-Z]{2,6}$/.test(parts[1]) && !STOP[parts[0].toLowerCase()] && !ACRO_DENY[parts[1]]) return 3;
    if (parts.length === 2 && /[A-Z][a-z0-9]+[A-Z]/.test(parts[0]) && /^[A-Z]{2,6}$/.test(parts[1]) && !ACRO_DENY[parts[1]]) return 4;
    for (var i = 0; i < parts.length; i++) {
      if (/[A-Z][a-z0-9]+[A-Z]/.test(parts[i]) || /\.[A-Za-z]{2,3}$/.test(parts[i])) return 4;
      if (/^[A-Z]{2,6}$/.test(parts[i]) && !ACRO_DENY[parts[i]]) return 3;
    }
    return 0;
  }

  function discoverUnknown(text, groups, seen) {
    var found = [];
    var seenLocal = {};
    function add(label, pri) {
      var clean = String(label || "").replace(/\s+/g, " ").trim();
      clean = clean.replace(/^[("'`[\]]+/, "").replace(/[)\]"'`,;:]+$/g, "");
      if (!/\.[A-Za-z]{2,3}$/.test(clean)) clean = clean.replace(/\.+$/g, "");
      if (/-(?:assisted|based|driven|oriented|related|level|facing|ready|first|side|party)$/i.test(clean)) return;
      if (clean.length < 3 || clean.length > 40) return;
      if (lexiconCovers(clean)) return;
      if (/\d/.test(clean) && !/[A-Za-z]/.test(clean)) return;
      var key = clean.toLowerCase();
      if (seen[key] || seenLocal[key]) return;
      if (isJunkLabel(clean)) return;
      if (String(text).toLowerCase().indexOf(key) < 0) return;
      seenLocal[key] = true;
      found.push({ label: clean, pri: pri });
    }
    function each(re, fn) {
      var flags = re.flags.indexOf("g") === -1 ? re.flags + "g" : re.flags;
      var r = new RegExp(re.source, flags);
      var m;
      while ((m = r.exec(text))) {
        fn(m);
        if (!m[0]) r.lastIndex += 1;
      }
    }
    each(/\b[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+){1,}\b/, function (m) { add(m[0], 4); });
    each(/\b[A-Za-z][A-Za-z0-9_-]*\.js\b/, function (m) { add(m[0], 4); });
    each(/\b([A-Z][A-Za-z0-9]*[A-Z][A-Za-z0-9]+)\s+\d+(?:\.\d+){1,2}\b/, function (m) { add(m[1], 3); });
    each(/\b([A-Z][A-Za-z0-9.+#-]{1,24}(?:\s+[A-Z][A-Za-z0-9.+#-]{1,24}){1,2})\b/, function (m) {
      var parts = m[1].split(/\s+/);
      if (parts.length > 3) return;
      var pri = phrasePriority(m[1]);
      if (!pri) return;
      var shaped = true;
      for (var p = 0; p < parts.length; p++) {
        var w = parts[p];
        var ok = /[A-Z][a-z0-9]+[A-Z]/.test(w) || /^[A-Z]{3,6}$/.test(w) || /\.js$/i.test(w) || SUFFIX_RE.test(w);
        if (!ok && /^[A-Z]{2}$/.test(w) && p > 0 && /[A-Z][a-z0-9]+[A-Z]/.test(parts[0])) ok = true;
        if (!ok && parts.length === 2 && p === 0 && SUFFIX_RE.test(parts[1]) && !STOP[w.toLowerCase()] && !SUFFIX_BAD[w.toLowerCase()]) ok = true;
        if (!ok) shaped = false;
      }
      if (shaped) add(m[1], pri);
    });
    each(/\b([A-Z]{3,6})\s*\/\s*([A-Z]{3,6})\b/, function (m) {
      if (!ACRO_DENY[m[1]]) add(m[1], 2);
      if (!ACRO_DENY[m[2]]) add(m[2], 2);
    });
    each(/\b(?:[Ee]xperience [Ww]ith|[Ff]amiliar [Ww]ith|[Pp]roficiency [Ii]n|[Kk]nowledge [Oo]f|[Ss]uch [Aa]s|[Uu]sing|[Ii]ncluding|[Vv]ia|[Ww]ith|[Oo]n|[Aa]nd)\s+([A-Z][A-Za-z0-9.+#-]{2,24}(?:\s+[A-Z][A-Za-z0-9.+#-]{2,24}){0,2})/g, function (m) {
      var span = m[1];
      var pri = phrasePriority(span);
      var parts = span.split(/\s+/);
      var head = parts[0];
      if (/^(?:Microsoft|Google|Amazon|Apache|IBM)$/.test(head) && parts.length >= 2) {
        add(parts.slice(1).join(" "), pri || 2);
        add(span, pri || 2);
      } else if (pri) add(span, pri);
      else if (parts.length === 1 && span.length >= 4) add(span, 2);
    });
    var lineList = String(text).split("\n");
    for (var li2 = 0; li2 < lineList.length; li2++) {
      if (/benefit|dental|vision|\b401\b|pto|parental|\bleave\b|insurance|wellness|vacation/i.test(lineList[li2])) continue;
      var bits = lineList[li2].split(/\s*,\s*/);
      var caps = [];
      for (var b = 0; b < bits.length; b++) {
        var tok = bits[b].replace(/^[^A-Za-z]+|[^A-Za-z0-9.+#-]+$/g, "");
        if (/^[A-Z][A-Za-z0-9.+#-]{2,}$/.test(tok)) caps.push(tok);
      }
      if (caps.length >= 3) {
        for (var c = 0; c < caps.length; c++) add(caps[c], 2);
      }
    }
    var lines = String(text).split("\n");
    for (var li = 0; li < lines.length; li++) {
      var raw = lines[li].trim();
      var body = raw.replace(/^(?:[-*•·▪‣–—]|\d+[.)])\s+/, "");
      if (body === raw) continue;
      if (body.length > 48 || body.split(/\s+/).length > 4) continue;
      var bullet = body.replace(/[.;:,]+$/, "");
      var bpri = phrasePriority(bullet);
      if (!bpri && /^[A-Z]{3,6}$/.test(bullet)) bpri = 2;
      if (!bpri && /[A-Z][a-z0-9]+[A-Z]/.test(bullet)) bpri = 4;
      if (bpri) add(bullet, bpri);
    }
    found.sort(function (a, b) { return b.pri - a.pri || b.label.length - a.label.length; });
    var kept = 0;
    for (var i = 0; i < found.length && kept < 5; i++) {
      var before = (groups.detected || []).length;
      pushTag(groups, seen, found[i].label, "detected");
      if ((groups.detected || []).length > before) kept += 1;
    }
  }

  function extractSkillGroups(input) {
    var groups = emptyGroups();
    var seen = {};
    var src = input || {};
    var blob = plainText((src.title || "") + "\n" + (src.description || src.job_description || ""), true);
    for (var i = 0; i < LEXICON.length; i++) {
      var row = LEXICON[i];
      if (row[1] === "other") {
        if (softAllowed(blob, row)) pushTag(groups, seen, row[0], row[1]);
      } else if (techAllowed(row[0], blob, row[2])) {
        pushTag(groups, seen, row[0], row[1]);
      }
    }
    if (GO_RE.test(blob)) pushTag(groups, seen, "Go", "languages");
    discoverUnknown(plainText(src.description || src.job_description || "", true), groups, seen);
    var tokens = structuredTokens(src);
    for (var t = 0; t < tokens.length; t++) {
      var token = tokens[t];
      var alias = ALIAS[token.toLowerCase()];
      if (alias && NAME_CAT[alias]) {
        pushTag(groups, seen, alias, NAME_CAT[alias]);
        continue;
      }
      var known = null;
      for (var n = 0; n < LEXICON.length; n++) {
        if (LEXICON[n][0].toLowerCase() === token.toLowerCase()) {
          known = LEXICON[n];
          break;
        }
      }
      if (known) pushTag(groups, seen, known[0], known[1]);
    }
    return groups;
  }

  function escapeHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  /* Display-only casing from the filter drawer (window.JHSkillLabel); plain text if it is absent. */
  function display(name) {
    return typeof root.JHSkillLabel === "function" ? root.JHSkillLabel(name) : name;
  }

  function renderSkillSectionsHtml(groups) {
    var g = groups || emptyGroups();
    var rows = [];
    for (var i = 0; i < CATEGORIES.length; i++) {
      var cat = CATEGORIES[i];
      var tags = g[cat.key] || [];
      if (!tags.length) continue;
      var chips = [];
      for (var j = 0; j < tags.length; j++) {
        chips.push('<span class="tag ' + cat.cls + '">' + escapeHtml(display(tags[j])) + "</span>");
      }
      rows.push(
        '<div class="skill-cat"><span class="skill-cat-label">' +
          escapeHtml(cat.label) +
          '</span><div class="meta-line">' +
          chips.join("") +
          "</div></div>"
      );
    }
    if (!rows.length) return "";
    return (
      '<section class="section" id="job-skills"><div class="sec-head"><span class="micro">Skills</span></div>' +
      rows.join("") +
      "</section>"
    );
  }

  root.SKILL_CATEGORIES = CATEGORIES;
  root.extractSkillGroups = extractSkillGroups;
  root.renderSkillSectionsHtml = renderSkillSectionsHtml;
})(typeof window !== "undefined" ? window : globalThis);
