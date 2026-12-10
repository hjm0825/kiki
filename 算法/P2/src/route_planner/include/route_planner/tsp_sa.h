
#ifndef INCLUDED_tsp_sa_h_
#define INCLUDED_tsp_sa_h_
/* 利用模拟退火算法求解tsp问题 */
#include <iostream>
// #include"ctime"
// #include"cstdio"
// #include"cstdlib"
// #include"cmath"
#include <time.h>
#include <stdio.h>
#include <math.h>
#include <stdlib.h>
#define MAX 10000
#define INF 10000000 
#define MYRAND_MAX 0x7fff
// #define E 0.000000001  // 迭代误差 
// #define L 20000    // 迭代次数 
// #define AT 0.999   // 降温系数 
// #define T 1       // 初始温度 
//using namespace std; 
 //
struct myelement{     //用来排序的数据结构 
		int data;  // 数据 
		int index;  // 序号 
};
class tsp_sa{
  public:
  	tsp_sa();
	tsp_sa(int n);

    ~tsp_sa();
	bool creatTsp(int n);
	bool setEdge(int n1, int n2, double value);
	bool calcPath(int start, int end, int mode);
	void rand_of_n(int* &s,int start); 
	void swapnode(int c1, int c2,int mode); 
//	void writefile(const char* file);

	double** edges_;
	int node_num_;
	int pair_num_;
	int* node_path_;
	double path_length_;
	double E_;// 0.000000001  // 迭代误差 
	double L_;// 20000    // 迭代次数 
	double AT_;// 0.999   // 降温系数 
	double T_;// 1       // 初始温度   初始温度越高，找到全局最优解可能最大，但是对应的花费时间也越长
};
 
 
 #endif
 

