package main

import (
	"context"
	"crypto/md5"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/http/cookiejar"
	"net/url"
	"os"
	"os/signal"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/JohannesKaufmann/html-to-markdown/v2/converter"
	"github.com/JohannesKaufmann/html-to-markdown/v2/plugin/base"
	"github.com/JohannesKaufmann/html-to-markdown/v2/plugin/commonmark"
	"github.com/JohannesKaufmann/html-to-markdown/v2/plugin/table"
	"github.com/dop251/goja"
	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
	_ "modernc.org/sqlite"

	pb "xianzhishequ/pb"
)

var errorLogger *log.Logger
var grpcClient pb.CaptchaSolverClient
var requestMutex sync.RWMutex

const (
	StatusPending          = 0
	StatusSuccess          = 1
	StatusFailed           = 2
	StatusPermanentFailure = 3
)

type NewsDetail struct {
	ID       int    `json:"id"`
	Title    string `json:"title"`
	Content  string `json:"content"`
	Subject  string `json:"subject"`
	Category struct {
		ID   int    `json:"id"`
		Name string `json:"name"`
		Rank int    `json:"rank"`
	} `json:"category"`
}

type CardImageData struct {
	Src    string  `json:"src"`
	Name   string  `json:"name"`
	Width  float64 `json:"width"`
	Height float64 `json:"height"`
}

func doRequest(client *http.Client, req *http.Request) (*http.Response, error) {
	requestMutex.RLock()
	defer requestMutex.RUnlock()
	return client.Do(req)
}

func InitDB() (*sql.DB, error) {
	db, err := sql.Open("sqlite", "./crawler.db?_pragma=busy_timeout=5000&_pragma=journal_mode=WAL")
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(1)

	createTableSQL := `CREATE TABLE IF NOT EXISTS articles (
		id INTEGER PRIMARY KEY,
		title TEXT,
		content TEXT,
		subject TEXT,
		category_id INTEGER,
		category_name TEXT,
		markdown_path TEXT,
		status INTEGER DEFAULT 0,
		error_msg TEXT,
		updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
	);`

	_, err = db.Exec(createTableSQL)
	if err != nil {
		return nil, err
	}

	return db, nil
}

func GetArticleStatus(db *sql.DB, id int) (int, error) {
	var status int
	err := db.QueryRow("SELECT status FROM articles WHERE id = ?", id).Scan(&status)
	if err == sql.ErrNoRows {
		return StatusPending, nil
	}
	if err != nil {
		return StatusPending, err
	}
	return status, nil
}

func SaveArticleSuccess(db *sql.DB, id int, news *NewsDetail, markdownPath string) error {
	query := `INSERT OR REPLACE INTO articles (id, title, content, subject, category_id, category_name, markdown_path, status, error_msg, updated_at) 
	VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)`
	_, err := db.Exec(query, id, news.Title, news.Content, news.Subject, news.Category.ID, news.Category.Name, markdownPath, StatusSuccess, "")
	return err
}

func SaveArticleFailure(db *sql.DB, id int, err error, isPermanent bool) error {
	status := StatusFailed
	if isPermanent {
		status = StatusPermanentFailure
	}
	query := `INSERT OR REPLACE INTO articles (id, status, error_msg, updated_at) 
	VALUES (?, ?, ?, CURRENT_TIMESTAMP)
	ON CONFLICT(id) DO UPDATE SET status=excluded.status, error_msg=excluded.error_msg, updated_at=CURRENT_TIMESTAMP`
	_, dbErr := db.Exec(query, id, status, err.Error())
	return dbErr
}

func downloadImage(client *http.Client, imgURL string, saveDir string) (string, error) {
	if err := os.MkdirAll(saveDir, 0755); err != nil {
		return "", err
	}

	hash := md5.Sum([]byte(imgURL))
	hashStr := hex.EncodeToString(hash[:])

	ext := ".png"
	if strings.Contains(imgURL, ".jpg") || strings.Contains(imgURL, ".jpeg") {
		ext = ".jpg"
	} else if strings.Contains(imgURL, ".gif") {
		ext = ".gif"
	} else if strings.Contains(imgURL, ".webp") {
		ext = ".webp"
	}

	filename := hashStr + ext
	localPath := filepath.Join(saveDir, filename)

	if _, err := os.Stat(localPath); err == nil {
		return "images/" + filename, nil
	}

	req, err := http.NewRequest("GET", imgURL, nil)
	if err != nil {
		return "", fmt.Errorf("create request failed: %w", err)
	}

	referer := "https://xz.aliyun.com/"
	if strings.Contains(imgURL, "jianshu.io") {
		referer = "https://www.jianshu.com/"
	}
	req.Header.Set("Referer", referer)
	req.Header.Set("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

	// Use proxy for GitHub images
	requestClient := client
	if strings.Contains(imgURL, "github.com") || strings.Contains(imgURL, "githubusercontent.com") {
		proxyUrl, _ := url.Parse("http://127.0.0.1:10808")
		requestClient = &http.Client{
			Transport: &http.Transport{
				Proxy: http.ProxyURL(proxyUrl),
			},
			Timeout: 30 * time.Second,
		}
	}

	resp, err := doRequest(requestClient, req)
	if err != nil {
		return "", fmt.Errorf("download failed: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		return "", fmt.Errorf("download failed, status: %d", resp.StatusCode)
	}

	file, err := os.Create(localPath)
	if err != nil {
		return "", fmt.Errorf("create file failed: %w", err)
	}
	defer file.Close()

	_, err = io.Copy(file, resp.Body)
	if err != nil {
		return "", fmt.Errorf("save file failed: %w", err)
	}

	return "images/" + filename, nil
}

func processCardTags(client *http.Client, html string, saveDir string, articleID int) string {
	cardRe := regexp.MustCompile(`<card[^>]*name="image"[^>]*value="data:([^"]*)"[^>]*></card>`)

	result := cardRe.ReplaceAllStringFunc(html, func(match string) string {
		valueRe := regexp.MustCompile(`value="data:([^"]*)"`)
		valueMatch := valueRe.FindStringSubmatch(match)
		if len(valueMatch) < 2 {
			return match
		}

		decoded, err := url.QueryUnescape(valueMatch[1])
		if err != nil {
			return match
		}

		var imgData CardImageData
		if err := json.Unmarshal([]byte(decoded), &imgData); err != nil {
			return match
		}

		localPath, err := downloadImage(client, imgData.Src, saveDir)
		if err != nil {
			return fmt.Sprintf(`<img src="%s" alt="%s" />`, imgData.Src, imgData.Name)
		}

		return fmt.Sprintf(`<img src="%s" alt="%s" />`, localPath, imgData.Name)
	})

	return result
}

func processCodeBlocks(html string, articleID int) string {
	codeRe := regexp.MustCompile(`<card[^>]*name="codeblock"[^>]*value="data:([^"]*)"[^>]*></card>`)

	result := codeRe.ReplaceAllStringFunc(html, func(match string) string {
		valueRe := regexp.MustCompile(`value="data:([^"]*)"`)
		valueMatch := valueRe.FindStringSubmatch(match)
		if len(valueMatch) < 2 {
			return match
		}

		decoded, err := url.QueryUnescape(valueMatch[1])
		if err != nil {
			return match
		}

		var codeData struct {
			Code string `json:"code"`
			Mode string `json:"mode"`
		}
		if err := json.Unmarshal([]byte(decoded), &codeData); err != nil {
			return match
		}

		escapedCode := strings.ReplaceAll(codeData.Code, "&", "&amp;")
		escapedCode = strings.ReplaceAll(escapedCode, "<", "&lt;")
		escapedCode = strings.ReplaceAll(escapedCode, ">", "&gt;")

		lang := codeData.Mode
		if lang == "plain" {
			lang = "text"
		}
		return fmt.Sprintf("<pre><code class=\"language-%s\">%s</code></pre>", lang, escapedCode)
	})

	return result
}

func processTableHeaders(html string) string {
	tableRe := regexp.MustCompile(`(?s)(<table[^>]*>.*?<tbody[^>]*>\s*)(<tr[^>]*>)(.*?)(</tr>)`)

	result := tableRe.ReplaceAllStringFunc(html, func(match string) string {
		firstRowRe := regexp.MustCompile(`(?s)(<table[^>]*>.*?<tbody[^>]*>\s*)(<tr[^>]*>)(.*?)(</tr>)`)
		return firstRowRe.ReplaceAllStringFunc(match, func(m string) string {
			parts := firstRowRe.FindStringSubmatch(m)
			if len(parts) < 5 {
				return m
			}
			content := parts[3]
			content = strings.ReplaceAll(content, "<td", "<th")
			content = strings.ReplaceAll(content, "</td>", "</th>")
			return parts[1] + parts[2] + content + parts[4]
		})
	})

	return result
}

func processStandardImages(client *http.Client, html string, saveDir string, articleID int) string {
	imgRe := regexp.MustCompile(`<img[^>]*src="(https?://[^"]+)"[^>]*>`)

	result := imgRe.ReplaceAllStringFunc(html, func(match string) string {
		srcRe := regexp.MustCompile(`src="(https?://[^"]+)"`)
		srcMatch := srcRe.FindStringSubmatch(match)
		if len(srcMatch) < 2 {
			return match
		}

		imgURL := srcMatch[1]
		localPath, err := downloadImage(client, imgURL, saveDir)
		if err != nil {
			return match
		}

		return strings.Replace(match, srcMatch[1], localPath, 1)
	})

	return result
}

// WAF Bypass Logic
func bypassWAF(bodyString string) (string, error) {
	reArg1 := regexp.MustCompile(`var arg1='(.*?)'`)
	matchesArg1 := reArg1.FindStringSubmatch(bodyString)
	if len(matchesArg1) < 2 {
		return "", fmt.Errorf("arg1 not found")
	}
	arg1 := matchesArg1[1]

	reScript := regexp.MustCompile(`(?s)<script name="aliyunwaf_.*?">(.*?)</script>`)
	matchesScript := reScript.FindStringSubmatch(bodyString)
	if len(matchesScript) < 2 {
		return "", fmt.Errorf("waf script not found")
	}
	jsCode := matchesScript[1]

	vm := goja.New()
	vm.Set("window", vm.GlobalObject())
	vm.Set("arg1", arg1)

	var cookieValue string
	vm.Set("reload", func(call goja.FunctionCall) goja.Value {
		cookieValue = call.Argument(0).String()
		return nil
	})

	_, err := vm.RunString(jsCode)
	if err != nil {
		return "", fmt.Errorf("js execution failed: %w", err)
	}

	if cookieValue == "" {
		return "", fmt.Errorf("cookie not calculated")
	}
	return cookieValue, nil
}

func FetchNewsDetailByID(id int) (*NewsDetail, error) {
	urlStr := fmt.Sprintf("https://xz.aliyun.com/news/%d", id)
	
	jar, _ := cookiejar.New(nil)
	client := &http.Client{
		Jar:     jar,
		Timeout: 30 * time.Second,
	}

	req, err := http.NewRequest("GET", urlStr, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

	resp, err := doRequest(client, req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()

	bodyBytes, err := io.ReadAll(resp.Body)
	if err != nil {
		return nil, err
	}
	bodyString := string(bodyBytes)

	// Check for Verification Text
	hasVerification := strings.Contains(bodyString, "别离开，为了更好的访问体验，请进行验证，通过后即可继续访问网页")

	// Check for WAF
	if !hasVerification && (strings.Contains(bodyString, "arg1") || strings.Contains(bodyString, "aliyun_waf")) {
		log.Printf("[%d] Detected WAF, attempting bypass...", id)
		cookieVal, err := bypassWAF(bodyString)
		if err != nil {
			return nil, fmt.Errorf("waf bypass failed: %w", err)
		}
		
		// Retry with cookie
		u, _ := url.Parse(urlStr)
		jar.SetCookies(u, []*http.Cookie{{Name: "acw_sc__v2", Value: cookieVal}})
		
		resp2, err := doRequest(client, req)
		if err != nil {
			return nil, err
		}
		defer resp2.Body.Close()
		bodyBytes, _ = io.ReadAll(resp2.Body)
		bodyString = string(bodyBytes)
	}

	// Check for Slider Captcha or if content is missing
	if hasVerification || strings.Contains(bodyString, "别离开，为了更好的访问体验，请进行验证，通过后即可继续访问网页") || strings.Contains(bodyString, "aliyunCaptcha-sliding-slider") || !strings.Contains(bodyString, "let newsDetail") {
		log.Printf("[%d] Detected Slider Captcha or missing content, calling Python service...", id)
		
		// Call gRPC
		// Acquire Write Lock to stop all other requests
		requestMutex.Lock()
		log.Printf("[%d] Acquired global lock, pausing other requests...", id)

		ctx, cancel := context.WithTimeout(context.Background(), 10*time.Minute)
		defer cancel()
		
		r, err := grpcClient.Solve(ctx, &pb.SolveRequest{Url: urlStr})
		
		// Release lock immediately after Python returns
		requestMutex.Unlock()
		log.Printf("[%d] Released global lock.", id)

		if err != nil {
			return nil, fmt.Errorf("grpc solve failed: %w", err)
		}
		
		if !r.Success {
			return nil, fmt.Errorf("python solver failed")
		}

		// If Python returned content, use it directly
		if r.Content != "" {
			bodyString = r.Content
		} else {
			// Otherwise use cookies to retry (though Python should ideally return content to avoid double fetch)
			// Update cookies
			u, _ := url.Parse(urlStr)
			var cookies []*http.Cookie
			for k, v := range r.Cookies {
				cookies = append(cookies, &http.Cookie{Name: k, Value: v})
			}
			jar.SetCookies(u, cookies)
			req.Header.Set("User-Agent", r.UserAgent)
			
			resp3, err := doRequest(client, req)
			if err != nil {
				return nil, err
			}
			defer resp3.Body.Close()
			bodyBytes, _ = io.ReadAll(resp3.Body)
			bodyString = string(bodyBytes)
		}
	}

	// Check for permanent failure
	if strings.Contains(bodyString, "资讯已被删除") || strings.Contains(bodyString, "您无权查看") || strings.Contains(bodyString, "s后自动返回") {
		return nil, fmt.Errorf("PERMANENT_FAILURE: id %d invalid", id)
	}

	// Extract JSON
	reStart := regexp.MustCompile(`let\s+newsDetail\s*=\s*`)
	loc := reStart.FindStringIndex(bodyString)
	if loc == nil {
		return nil, fmt.Errorf("newsDetail not found")
	}

	startSearch := loc[1]
	jsonStart := strings.Index(bodyString[startSearch:], "{")
	if jsonStart == -1 {
		return nil, fmt.Errorf("json start not found")
	}
	jsonStart += startSearch

	balance := 0
	inString := false
	escape := false
	jsonEnd := -1

	for i := jsonStart; i < len(bodyString); i++ {
		char := bodyString[i]
		if escape {
			escape = false
			continue
		}
		if char == '\\' {
			escape = true
			continue
		}
		if char == '"' {
			inString = !inString
		}
		if !inString {
			if char == '{' {
				balance++
			} else if char == '}' {
				balance--
				if balance == 0 {
					jsonEnd = i + 1
					break
				}
			}
		}
	}

	if jsonEnd == -1 {
		return nil, fmt.Errorf("json end not found")
	}

	jsonStr := bodyString[jsonStart:jsonEnd]
	var news NewsDetail
	if err := json.Unmarshal([]byte(jsonStr), &news); err != nil {
		return nil, fmt.Errorf("json unmarshal failed: %w", err)
	}

	return &news, nil
}

func worker(id int, db *sql.DB, jobs <-chan int, wg *sync.WaitGroup, rateLimiter <-chan time.Time) {
	defer wg.Done()
	
	// Create a client for image downloading
	client := &http.Client{Timeout: 30 * time.Second}

	for articleID := range jobs {
		status, err := GetArticleStatus(db, articleID)
		if err != nil {
			log.Printf("[%d] DB Error: %v", articleID, err)
			continue
		}

		if status == StatusSuccess {
			continue
		}
		if status == StatusPermanentFailure {
			continue
		}

		var news *NewsDetail
		for {
			<-rateLimiter

			log.Printf("[%d] Fetching...", articleID)
			var err error
			news, err = FetchNewsDetailByID(articleID)
			if err == nil {
				break
			}

			isPerm := strings.Contains(err.Error(), "PERMANENT_FAILURE")
			log.Printf("[%d] Failed: %v", articleID, err)
			SaveArticleFailure(db, articleID, err, isPerm)

			if isPerm {
				news = nil
				break
			}

			log.Printf("[%d] Retrying in 5 seconds...", articleID)
			time.Sleep(5 * time.Second)
		}

		if news == nil {
			continue
		}

		articleDir := fmt.Sprintf("articles/%d", articleID)
		imagesDir := filepath.Join(articleDir, "images")

		processedHTML := processCardTags(client, news.Content, imagesDir, articleID)
		processedHTML = processCodeBlocks(processedHTML, articleID)
		processedHTML = processStandardImages(client, processedHTML, imagesDir, articleID)
		processedHTML = processTableHeaders(processedHTML)

		conv := converter.NewConverter(
			converter.WithPlugins(
				base.NewBasePlugin(),
				commonmark.NewCommonmarkPlugin(),
				table.NewTablePlugin(),
			),
		)

		markdown, err := conv.ConvertString(processedHTML)
		if err != nil {
			log.Printf("[%d] Convert Error: %v", articleID, err)
			SaveArticleFailure(db, articleID, err, false)
			continue
		}

		markdown = fmt.Sprintf("# %s\n\n%s", news.Title, markdown)

		if err := os.MkdirAll(articleDir, 0755); err != nil {
			log.Printf("[%d] Mkdir Error: %v", articleID, err)
			continue
		}

		mdPath := filepath.Join(articleDir, "index.md")
		if err := os.WriteFile(mdPath, []byte(markdown), 0644); err != nil {
			log.Printf("[%d] Write Error: %v", articleID, err)
			continue
		}

		SaveArticleSuccess(db, articleID, news, mdPath)
		log.Printf("[%d] Success", articleID)
	}
}

func main() {
	logFile, err := os.OpenFile("errors.log", os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0644)
	if err != nil {
		log.Fatal(err)
	}
	defer logFile.Close()
	errorLogger = log.New(logFile, "", log.LstdFlags)

	db, err := InitDB()
	if err != nil {
		log.Fatal(err)
	}
	defer db.Close()

	// Connect to gRPC server
	conn, err := grpc.Dial("localhost:50051", grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		log.Fatalf("did not connect: %v", err)
	}
	defer conn.Close()
	grpcClient = pb.NewCaptchaSolverClient(conn)

	workerCount := 5
	rateLimiter := time.Tick(500 * time.Millisecond)
	jobs := make(chan int, 100)
	var wg sync.WaitGroup

	for w := 0; w < workerCount; w++ {
		wg.Add(1)
		go worker(w, db, jobs, &wg, rateLimiter)
	}

	sigChan := make(chan os.Signal, 1)
	signal.Notify(sigChan, os.Interrupt, syscall.SIGTERM)

	go func() {
		// Start from 1 or last checked ID
		for i := 1; i <= 1000000; i++ {
			select {
			case <-sigChan:
				close(jobs)
				return
			default:
				jobs <- i
			}
		}
		close(jobs)
	}()

	wg.Wait()
	log.Println("Done.")
}
